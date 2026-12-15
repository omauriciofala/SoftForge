import React, { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconAlertCircle,
  IconArrowLeft,
  IconArrowRight,
  IconBuildingBank,
  IconCheck,
  IconExternalLink,
  IconPlayerPlay,
  IconRefresh,
} from "@tabler/icons-react";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import {
  resolveContaAzulCapabilities,
  toolboxApi,
  toolboxKeys,
  type ToolboxContaAzulImportOptions,
  type ToolboxContaAzulPreviewResponse,
} from "../toolboxApi";

interface ContaAzulImportWizardDialogProps {
  open: boolean;
  onClose: () => void;
  workspaceId: string;
  initialConnectionId?: string | null;
  initialStep?: 1 | 2;
  onCreatedJob?: (jobId: string) => void;
}

const DEFAULT_OPTIONS: ToolboxContaAzulImportOptions = {
  import_pessoas: true,
  import_accounts: true,
  import_categories: true,
  import_cost_centers: true,
  import_payables: true,
  import_receivables: true,
  period_mode: "last_year",
  date_from: null,
  date_to: null,
  status_filter: "all",
  conflict_mode: "create_only",
  reconcile_balances: true,
  import_cancelled: true,
  replace_seed_catalogs: false,
};

const PERIOD_OPTIONS: SearchableOption[] = [
  { value: "last_year", label: "Último ano e próximos 12 meses" },
  { value: "all", label: "Histórico completo" },
  { value: "custom", label: "Período personalizado" },
];

const STATUS_OPTIONS: SearchableOption[] = [
  { value: "all", label: "Todos (Em aberto e Quitados)" },
  { value: "open", label: "Somente em aberto" },
  { value: "paid", label: "Somente quitados" },
];

const CONFLICT_OPTIONS: SearchableOption[] = [
  { value: "create_only", label: "Apenas criar novos / pular existentes" },
  { value: "upsert_imported", label: "Atualizar registros já importados" },
];

const ENTITY_LABELS: Record<string, string> = {
  pessoas: "Pessoas (Clientes, Fornecedores e Transportadoras)",
  accounts: "Contas Financeiras e Carteiras",
  categories: "Categorias Financeiras",
  cost_centers: "Centros de Custo",
  payables: "Contas a Pagar (Parcelas, Rateios e Baixas)",
  receivables: "Contas a Receber (Parcelas, Rateios e Baixas)",
};

function brToIsoDate(br: string): string | null {
  const clean = br.trim();
  if (!clean) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(clean)) return clean;
  const parts = clean.split("/");
  if (parts.length === 3 && parts[2].length === 4) {
    return `${parts[2]}-${parts[1].padStart(2, "0")}-${parts[0].padStart(2, "0")}`;
  }
  return null;
}

function extractErrorMsg(err: unknown, fallback: string): string {
  const anyErr = err as {
    response?: { data?: { message?: string; detail?: string } };
    message?: string;
  };
  return (
    anyErr?.response?.data?.message ||
    anyErr?.response?.data?.detail ||
    anyErr?.message ||
    fallback
  );
}

export const ContaAzulImportWizardDialog: React.FC<ContaAzulImportWizardDialogProps> = ({
  open,
  onClose,
  workspaceId,
  initialConnectionId,
  initialStep = 1,
  onCreatedJob,
}) => {
  const { navigate } = useRouter();
  const queryClient = useQueryClient();

  const [step, setStep] = useState<1 | 2 | 3>(initialStep);
  const [selectedConnectionId, setSelectedConnectionId] = useState(initialConnectionId || "");
  const [newConnName, setNewConnName] = useState("");
  const [options, setOptions] = useState<ToolboxContaAzulImportOptions>(DEFAULT_OPTIONS);
  const [dateFromBr, setDateFromBr] = useState("");
  const [dateToBr, setDateToBr] = useState("");
  const [previewData, setPreviewData] = useState<ToolboxContaAzulPreviewResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setErrorMsg(null);
    setPreviewData(null);
    setStep(initialStep);
    if (initialConnectionId) {
      setSelectedConnectionId(initialConnectionId);
    }
  }, [open, initialConnectionId, initialStep]);

  const connectionsQuery = useQuery({
    queryKey: toolboxKeys.contaAzulConnections(workspaceId),
    queryFn: () => toolboxApi.listContaAzulConnections(workspaceId),
    enabled: open && Boolean(workspaceId),
  });

  const oauthCfgQuery = useQuery({
    queryKey: toolboxKeys.contaAzulOAuthConfig(workspaceId),
    queryFn: () => toolboxApi.getContaAzulOAuthConfig(workspaceId),
    enabled: open && Boolean(workspaceId),
  });

  const connections = useMemo(
    () => (Array.isArray(connectionsQuery.data) ? connectionsQuery.data : []),
    [connectionsQuery.data]
  );
  const validOAuthCfg =
    oauthCfgQuery.data &&
    !Array.isArray(oauthCfgQuery.data) &&
    typeof oauthCfgQuery.data === "object" &&
    "redirect_uri" in oauthCfgQuery.data
      ? oauthCfgQuery.data
      : null;
  const oauthConfigured = Boolean(validOAuthCfg?.effective_configured);
  const integrationExplicitlyDisabled = Boolean(validOAuthCfg && validOAuthCfg.is_enabled === false);
  const caps = useMemo(
    () => resolveContaAzulCapabilities(validOAuthCfg?.capabilities),
    [validOAuthCfg]
  );

  useEffect(() => {
    if (!open) return;
    setOptions((prev) => ({
      ...prev,
      import_pessoas: caps.import_pessoas ? prev.import_pessoas : false,
      import_accounts: caps.import_accounts ? prev.import_accounts : false,
      import_categories: caps.import_categories ? prev.import_categories : false,
      import_cost_centers: caps.import_cost_centers ? prev.import_cost_centers : false,
      import_payables: caps.import_payables ? prev.import_payables : false,
      import_receivables: caps.import_receivables ? prev.import_receivables : false,
      reconcile_balances: caps.allow_reconcile_balances ? prev.reconcile_balances : false,
    }));
  }, [open, caps]);

  useEffect(() => {
    if (!open || selectedConnectionId || connections.length === 0) return;
    setSelectedConnectionId(connections[0].id);
  }, [open, selectedConnectionId, connections]);

  const connectionOptions: SearchableOption[] = useMemo(
    () =>
      connections.map((c) => ({
        value: c.id,
        label: c.name,
        subtitle: c.company_name || "Conta Azul API v2",
      })),
    [connections]
  );

  const authorizeMutation = useMutation({
    mutationFn: () =>
      toolboxApi.authorizeContaAzulOAuth(workspaceId, {
        connection_name: newConnName.trim() || undefined,
        return_path: "/tools/conta-azul",
      }),
    onSuccess: (res) => {
      window.location.href = res.authorization_url;
    },
    onError: (err) => setErrorMsg(extractErrorMsg(err, "Erro ao iniciar autorização OAuth.")),
  });

  const isUnilateralFinancial = options.import_receivables !== options.import_payables;
  const effectiveReconcileBalances =
    caps.allow_reconcile_balances && !isUnilateralFinancial ? options.reconcile_balances : false;

  const effectiveOptions = useMemo<ToolboxContaAzulImportOptions>(() => {
    const base = {
      ...options,
      reconcile_balances: effectiveReconcileBalances,
    };
    if (options.period_mode !== "custom") {
      return { ...base, date_from: null, date_to: null };
    }
    return {
      ...base,
      date_from: brToIsoDate(dateFromBr),
      date_to: brToIsoDate(dateToBr),
    };
  }, [options, dateFromBr, dateToBr, effectiveReconcileBalances]);

  const previewMutation = useMutation({
    mutationFn: () =>
      toolboxApi.previewContaAzulImport(workspaceId, selectedConnectionId, effectiveOptions),
    onSuccess: (data) => {
      setPreviewData(data);
      setErrorMsg(null);
      setStep(3);
    },
    onError: (err) => setErrorMsg(extractErrorMsg(err, "Não foi possível consultar prévia no Conta Azul.")),
  });

  const createJobMutation = useMutation({
    mutationFn: () =>
      toolboxApi.createContaAzulJob(workspaceId, {
        connection_id: selectedConnectionId,
        options: effectiveOptions,
      }),
    onSuccess: (job) => {
      queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulJobs(workspaceId) });
      onCreatedJob?.(job.id);
      onClose();
    },
    onError: (err) => setErrorMsg(extractErrorMsg(err, "Falha ao iniciar job de importação.")),
  });

  const anyBlockSelected =
    options.import_pessoas ||
    options.import_accounts ||
    options.import_categories ||
    options.import_cost_centers ||
    options.import_payables ||
    options.import_receivables;

  const stepLabels = [
    { num: 1, title: "Conexão" },
    { num: 2, title: "Escopo & Regras" },
    { num: 3, title: "Prévia & Iniciar" },
  ];

  return (
    <Modal
      open={open}
      onClose={onClose}
      size="lg"
      title="Assistente de Importação Conta Azul"
      subtitle="Conecte sua empresa no Conta Azul (API v2) e importe Pessoas, Cadastros e Financeiro com conciliação de saldos."
      headerActions={
        <div className="hidden sm:flex items-center gap-2 text-[11px]">
          {stepLabels.map((item, idx) => {
            const active = step === item.num;
            const done = step > item.num;
            return (
              <React.Fragment key={item.num}>
                <div
                  className={`flex items-center gap-1.5 ${
                    active ? "font-semibold text-primary" : "text-muted-foreground"
                  }`}
                >
                  <span
                    className={`flex h-5 w-5 items-center justify-center rounded-full border text-[10px] ${
                      done
                        ? "border-emerald-500 bg-emerald-500 text-white"
                        : active
                          ? "border-primary bg-primary text-primary-foreground"
                          : "border-border bg-muted"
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
                onClick={() => setStep((s) => (s > 1 ? ((s - 1) as 1 | 2 | 3) : s))}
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
            {step === 1 && (
              <Button
                type="button"
                size="sm"
                disabled={!selectedConnectionId || !oauthConfigured || !caps.allow_import}
                onClick={() => {
                  setErrorMsg(null);
                  setStep(2);
                }}
              >
                Avançar
                <IconArrowRight size={15} className="ml-1.5" />
              </Button>
            )}
            {step === 2 && (
              <Button
                type="button"
                size="sm"
                disabled={!anyBlockSelected || !caps.allow_import || previewMutation.isPending}
                onClick={() => previewMutation.mutate()}
              >
                {previewMutation.isPending ? "Consultando Prévia..." : "Gerar Prévia"}
                <IconArrowRight size={15} className="ml-1.5" />
              </Button>
            )}
            {step === 3 && (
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
          <div className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
            <IconAlertCircle size={16} />
            <span>{errorMsg}</span>
          </div>
        )}

        {step === 1 && (
          <div className="space-y-4">
            {connections.length > 0 && (
              <div className="space-y-1.5">
                <label className="text-xs font-medium text-foreground">
                  Selecionar conexão Conta Azul existente
                </label>
                <SearchableSelect
                  options={connectionOptions}
                  value={selectedConnectionId}
                  onChange={setSelectedConnectionId}
                  placeholder="Escolha uma empresa conectada..."
                />
              </div>
            )}

            <div className="rounded-lg border border-border bg-muted/20 p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <IconBuildingBank size={18} className="text-primary" />
                  <div>
                    <div className="text-xs font-semibold text-foreground">
                      Conectar nova empresa Conta Azul via OAuth 2.0
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Você será redirecionado para autorizar o acesso seguro da API v2.
                    </div>
                  </div>
                </div>
              </div>

              {!oauthConfigured ? (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs">
                  <span>
                    {integrationExplicitlyDisabled
                      ? "A integração Conta Azul está desativada neste workspace."
                      : "Credenciais OAuth 2.0 do Conta Azul ainda não configuradas neste workspace."}
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      onClose();
                      navigate("/tools/conexoes/conta-azul");
                    }}
                  >
                    Configurar em Conexões
                    <IconExternalLink size={14} className="ml-1.5" />
                  </Button>
                </div>
              ) : !caps.allow_import ? (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 p-3 text-xs">
                  <span>
                    Importação de dados desabilitada nas permissões do Conta Azul deste workspace.
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      onClose();
                      navigate("/tools/conexoes/conta-azul");
                    }}
                  >
                    Ajustar Permissões
                    <IconExternalLink size={14} className="ml-1.5" />
                  </Button>
                </div>
              ) : (
                <div className="flex flex-col sm:flex-row gap-2">
                  <Input
                    value={newConnName}
                    onChange={(e) => setNewConnName(e.target.value)}
                    placeholder="Apelido da empresa (opcional, ex: Matriz Conta Azul)"
                    className="flex-1"
                  />
                  <Button
                    type="button"
                    size="sm"
                    disabled={authorizeMutation.isPending}
                    onClick={() => authorizeMutation.mutate()}
                  >
                    <IconExternalLink size={14} className="mr-1.5" />
                    {authorizeMutation.isPending ? "Redirecionando..." : "Conectar com Conta Azul"}
                  </Button>
                </div>
              )}
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="space-y-4">
            <div className="space-y-2">
              <div className="text-xs font-semibold text-foreground">
                Módulos para importar (em ordem automática de dependências)
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {(
                  [
                    ["import_pessoas", "Pessoas (Clientes / Fornecedores)"],
                    ["import_accounts", "Contas Financeiras / Caixas"],
                    ["import_categories", "Categorias (Plano de Contas)"],
                    ["import_cost_centers", "Centros de Custo"],
                    ["import_payables", "Contas a Pagar + Rateios + Baixas"],
                    ["import_receivables", "Contas a Receber + Rateios + Baixas"],
                  ] as const
                ).map(([key, label]) => {
                  const moduleAllowed = caps[key];
                  return (
                    <label
                      key={key}
                      className={`flex items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs ${
                        moduleAllowed ? "cursor-pointer" : "cursor-not-allowed opacity-60"
                      }`}
                    >
                      <div>
                        <div>{label}</div>
                        {!moduleAllowed && (
                          <div className="text-[10px] text-muted-foreground">
                            Desabilitado nas permissões
                          </div>
                        )}
                      </div>
                      <Switch
                        checked={moduleAllowed ? Boolean(options[key]) : false}
                        disabled={!moduleAllowed}
                        onCheckedChange={(checked) =>
                          setOptions((prev) => ({ ...prev, [key]: checked }))
                        }
                      />
                    </label>
                  );
                })}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-xs font-medium text-foreground">
                  Período de vencimento dos lançamentos
                </label>
                <SearchableSelect
                  options={PERIOD_OPTIONS}
                  value={options.period_mode}
                  onChange={(val) =>
                    setOptions((prev) => ({
                      ...prev,
                      period_mode: val as ToolboxContaAzulImportOptions["period_mode"],
                    }))
                  }
                />
              </div>

              <div className="space-y-1">
                <label className="text-xs font-medium text-foreground">
                  Status dos títulos
                </label>
                <SearchableSelect
                  options={STATUS_OPTIONS}
                  value={options.status_filter}
                  onChange={(val) =>
                    setOptions((prev) => ({
                      ...prev,
                      status_filter: val as ToolboxContaAzulImportOptions["status_filter"],
                    }))
                  }
                />
              </div>
            </div>

            {options.period_mode === "custom" && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Data inicial</label>
                  <MaskedInput
                    mask="date"
                    value={dateFromBr}
                    onChange={(e) => setDateFromBr(e.target.value)}
                    placeholder="DD/MM/AAAA"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-medium text-foreground">Data final</label>
                  <MaskedInput
                    mask="date"
                    value={dateToBr}
                    onChange={(e) => setDateToBr(e.target.value)}
                    placeholder="DD/MM/AAAA"
                  />
                </div>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-end">
              <div className="space-y-1">
                <label className="text-xs font-medium text-foreground">
                  Política para registros já existentes
                </label>
                <SearchableSelect
                  options={CONFLICT_OPTIONS}
                  value={options.conflict_mode}
                  onChange={(val) =>
                    setOptions((prev) => ({
                      ...prev,
                      conflict_mode: val as ToolboxContaAzulImportOptions["conflict_mode"],
                    }))
                  }
                />
              </div>

              <div className="space-y-2">
                <label className="flex items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs cursor-pointer">
                  <span>Conciliar saldo inicial das contas automaticamente</span>
                  <Switch
                    checked={effectiveReconcileBalances}
                    disabled={isUnilateralFinancial || !caps.allow_reconcile_balances}
                    onCheckedChange={(checked) =>
                      setOptions((prev) => ({ ...prev, reconcile_balances: checked }))
                    }
                  />
                </label>
                {!caps.allow_reconcile_balances ? (
                  <p className="text-[11px] text-amber-600 dark:text-amber-400">
                    Reconciliação de saldos desabilitada nas permissões do Conta Azul deste workspace.
                  </p>
                ) : isUnilateralFinancial ? (
                  <p className="text-[11px] text-amber-600 dark:text-amber-400">
                    Conciliação de saldo desativada ao importar apenas um lado (Receber ou Pagar) para evitar distorção do saldo inicial.
                  </p>
                ) : null}
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              <label className="flex items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs cursor-pointer">
                <span>Importar perdidos, cancelados e renegociados como Cancelados</span>
                <Switch
                  checked={options.import_cancelled ?? true}
                  onCheckedChange={(checked) =>
                    setOptions((prev) => ({ ...prev, import_cancelled: checked }))
                  }
                />
              </label>

              <label className="flex items-center justify-between gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs cursor-pointer">
                <div>
                  <div>Substituir cadastros padrão sem uso pelos do Conta Azul</div>
                  <div className="text-[10px] text-muted-foreground">
                    Remove contas, categorias e centros de custo seed sem lançamentos após importar os reais.
                  </div>
                </div>
                <Switch
                  checked={Boolean(options.replace_seed_catalogs)}
                  onCheckedChange={(checked) =>
                    setOptions((prev) => ({ ...prev, replace_seed_catalogs: checked }))
                  }
                />
              </label>
            </div>
          </div>
        )}

        {step === 3 && (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <div className="text-xs font-semibold text-foreground">
                  Prévia dos registros localizados no Conta Azul
                </div>
                {previewData && (
                  <div className="text-[11px] text-muted-foreground">
                    Janela financeira: {previewData.date_from} até {previewData.date_to} · Estimativa total:{" "}
                    <strong>{previewData.total_estimated.toLocaleString("pt-BR")}</strong> itens
                  </div>
                )}
              </div>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={previewMutation.isPending}
                onClick={() => previewMutation.mutate()}
              >
                <IconRefresh size={14} className="mr-1.5" />
                Atualizar
              </Button>
            </div>

            {previewData && (
              <div className="space-y-3">
                {Array.isArray(previewData.warnings) && previewData.warnings.length > 0 && (
                  <div className="space-y-1.5">
                    {previewData.warnings.map((w, idx) => (
                      <div
                        key={idx}
                        className="flex items-start gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300"
                      >
                        <IconAlertCircle size={15} className="mt-0.5 shrink-0" />
                        <span>{w}</span>
                      </div>
                    ))}
                  </div>
                )}

                <div className="rounded-lg border border-border divide-y divide-border bg-card">
                  {Object.entries(previewData.counts).map(([key, count]) => (
                    <div key={key} className="flex items-center justify-between px-4 py-2.5 text-xs">
                      <span className="text-foreground">{ENTITY_LABELS[key] || key}</span>
                      <span className="font-mono font-semibold text-primary">
                        {count.toLocaleString("pt-BR")}
                      </span>
                    </div>
                  ))}
                </div>

                {previewData.samples &&
                  Object.entries(previewData.samples).some(([, list]) => list && list.length > 0) && (
                    <div className="space-y-2">
                      <div className="text-xs font-semibold text-foreground">
                        Amostra real localizada (até 5 registros por bloco)
                      </div>
                      <div className="max-h-56 overflow-y-auto rounded-lg border border-border bg-muted/20 divide-y divide-border text-[11px]">
                        {Object.entries(previewData.samples)
                          .filter(([, list]) => Array.isArray(list) && list.length > 0)
                          .map(([key, list]) => (
                            <div key={key} className="p-3 space-y-1.5">
                              <div className="font-semibold text-foreground">
                                {ENTITY_LABELS[key] || key}
                              </div>
                              <ul className="space-y-1 text-muted-foreground">
                                {list.map((item, i) => {
                                  const title = String(
                                    item.description || item.name || item.id || "Registro"
                                  );
                                  const extra =
                                    key === "receivables" || key === "payables"
                                      ? [
                                          item.party_name ? String(item.party_name) : null,
                                          item.due_date ? String(item.due_date) : null,
                                          typeof item.amount === "number"
                                            ? `R$ ${item.amount.toLocaleString("pt-BR", { minimumFractionDigits: 2 })}`
                                            : null,
                                          item.status ? String(item.status) : null,
                                        ]
                                          .filter(Boolean)
                                          .join(" · ")
                                      : [
                                          item.account_type || item.type || item.document || null,
                                          item.email || null,
                                        ]
                                          .filter(Boolean)
                                          .map(String)
                                          .join(" · ");
                                  return (
                                    <li
                                      key={String(item.id || i)}
                                      className="flex flex-wrap items-center justify-between gap-2"
                                    >
                                      <span className="text-foreground truncate max-w-[320px]">
                                        {title}
                                      </span>
                                      {extra && (
                                        <span className="font-mono text-[10px] text-muted-foreground">
                                          {extra}
                                        </span>
                                      )}
                                    </li>
                                  );
                                })}
                              </ul>
                            </div>
                          ))}
                      </div>
                    </div>
                  )}
              </div>
            )}
          </div>
        )}
      </div>
    </Modal>
  );
};
