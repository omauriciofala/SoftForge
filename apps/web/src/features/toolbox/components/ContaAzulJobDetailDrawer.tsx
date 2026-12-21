import React, { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconAlertTriangle,
  IconArrowBackUp,
  IconPlayerPause,
  IconPlayerPlay,
  IconRefresh,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { Modal } from "@/components/ui/modal";
import { StatusBadge, type StatusBadgeVariant } from "@/components/ui/status-badge";
import {
  formatContaAzulJobProgressContext,
  getToolboxErrorMessage,
  resolveContaAzulCapabilities,
  toolboxApi,
  toolboxKeys,
  type ToolboxContaAzulRevertResponse,
  type ToolboxErpImportJob,
} from "../toolboxApi";

interface ContaAzulJobDetailDrawerProps {
  workspaceId: string;
  jobId: string | null;
  onClose: () => void;
}

const STATUS_META: Record<string, { label: string; variant: StatusBadgeVariant }> = {
  pending: { label: "Na fila", variant: "info" },
  running: { label: "Importando", variant: "primary" },
  paused: { label: "Pausado", variant: "warning" },
  completed: { label: "Concluído", variant: "success" },
  completed_with_errors: { label: "Concluído c/ ressalvas", variant: "warning" },
  failed: { label: "Falhou", variant: "danger" },
  cancelled: { label: "Cancelado", variant: "neutral" },
  reverted: { label: "Revertido", variant: "neutral" },
};

const ENTITY_NAMES: Record<string, string> = {
  person: "Pessoas",
  account: "Contas Financeiras",
  category: "Categorias",
  cost_center: "Centros de Custo",
  payable: "Contas a Pagar",
  receivable: "Contas a Receber",
  transfer: "Transferências entre Contas",
  balance_reconciliation: "Conciliação de Saldos",
  seed_cleanup: "Limpeza de Cadastros Seed",
  attachment: "Anexos",
  reverted: "Registros Revertidos",
};

export const ContaAzulJobDetailDrawer: React.FC<ContaAzulJobDetailDrawerProps> = ({
  workspaceId,
  jobId,
  onClose,
}) => {
  const queryClient = useQueryClient();
  const [confirmRevert, setConfirmRevert] = useState(false);
  const [revertResult, setRevertResult] = useState<ToolboxContaAzulRevertResponse | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    setConfirmRevert(false);
    setRevertResult(null);
    setActionError(null);
  }, [jobId]);

  const jobQuery = useQuery({
    queryKey: toolboxKeys.contaAzulJobDetail(workspaceId, jobId || ""),
    queryFn: () => toolboxApi.getContaAzulJob(workspaceId, jobId!),
    enabled: Boolean(workspaceId && jobId),
    refetchInterval: (query) => {
      const st = (query.state.data as ToolboxErpImportJob | undefined)?.status;
      return st === "pending" || st === "running" ? 3000 : false;
    },
  });

  const errorsQuery = useQuery({
    queryKey: toolboxKeys.contaAzulJobErrors(workspaceId, jobId || ""),
    queryFn: () => toolboxApi.listContaAzulJobErrors(workspaceId, jobId!),
    enabled: Boolean(workspaceId && jobId),
    refetchInterval: () => {
      const st = jobQuery.data?.status;
      return st === "pending" || st === "running" ? 5000 : false;
    },
  });

  const oauthCfgQuery = useQuery({
    queryKey: toolboxKeys.contaAzulOAuthConfig(workspaceId),
    queryFn: () => toolboxApi.getContaAzulOAuthConfig(workspaceId),
    enabled: Boolean(workspaceId && jobId),
  });

  const invalidateAll = () => {
    if (!jobId) return;
    queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulJobs(workspaceId) });
    queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulJobDetail(workspaceId, jobId) });
    queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulJobErrors(workspaceId, jobId) });
  };

  const pauseMutation = useMutation({
    mutationFn: () => toolboxApi.pauseContaAzulJob(workspaceId, jobId!),
    onSuccess: invalidateAll,
  });
  const resumeMutation = useMutation({
    mutationFn: () => toolboxApi.resumeContaAzulJob(workspaceId, jobId!),
    onSuccess: invalidateAll,
  });
  const cancelMutation = useMutation({
    mutationFn: () => toolboxApi.cancelContaAzulJob(workspaceId, jobId!),
    onSuccess: invalidateAll,
  });
  const deltaMutation = useMutation({
    mutationFn: () => toolboxApi.deltaSyncContaAzulJob(workspaceId, jobId!),
    onSuccess: invalidateAll,
  });
  const revertMutation = useMutation({
    mutationFn: () => toolboxApi.revertContaAzulJob(workspaceId, jobId!),
    onSuccess: (res) => {
      setConfirmRevert(false);
      setRevertResult(res);
      setActionError(null);
      invalidateAll();
    },
    onError: (err) => {
      setConfirmRevert(false);
      setActionError(getToolboxErrorMessage(err, "Falha ao reverter importação."));
    },
  });

  const job = jobQuery.data;
  const errors = Array.isArray(errorsQuery.data) ? errorsQuery.data : [];
  const validOAuthCfg =
    oauthCfgQuery.data &&
    !Array.isArray(oauthCfgQuery.data) &&
    typeof oauthCfgQuery.data === "object" &&
    "redirect_uri" in oauthCfgQuery.data
      ? oauthCfgQuery.data
      : null;
  const integrationDisabled = Boolean(validOAuthCfg && validOAuthCfg.is_enabled === false);
  const caps = resolveContaAzulCapabilities(validOAuthCfg?.capabilities);

  const canResume = Boolean(
    job && (job.status === "paused" || job.status === "failed") && !integrationDisabled && caps.allow_import
  );
  const canDelta = Boolean(
    job &&
      job.status !== "pending" &&
      job.status !== "running" &&
      job.status !== "reverted" &&
      !integrationDisabled &&
      caps.allow_delta_sync
  );
  const canRevert = Boolean(
    job &&
      ["completed", "completed_with_errors", "failed", "cancelled"].includes(job.status) &&
      job.created_count > 0 &&
      !integrationDisabled &&
      caps.allow_revert
  );
  const meta = STATUS_META[job?.status || "pending"] || {
    label: job?.status || "",
    variant: "neutral",
  };

  return (
    <Modal
      open={Boolean(jobId)}
      onClose={onClose}
      size="lg"
      title={job ? job.connection_name || "Importação Conta Azul" : "Detalhes da Importação"}
      subtitle={job ? `Conta Azul API v2 · Execução #${job.runs_count}` : undefined}
      headerActions={
        job ? (
          <StatusBadge variant={meta.variant} dot>
            {meta.label}
          </StatusBadge>
        ) : undefined
      }
      footer={
        job ? (
          <div className="flex w-full flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              {(job.status === "pending" || job.status === "running") && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={pauseMutation.isPending}
                  onClick={() => pauseMutation.mutate()}
                >
                  <IconPlayerPause size={14} className="mr-1.5" />
                  Pausar
                </Button>
              )}
              {canResume && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={resumeMutation.isPending}
                  onClick={() => resumeMutation.mutate()}
                >
                  <IconPlayerPlay size={14} className="mr-1.5" />
                  Retomar
                </Button>
              )}
              {canDelta && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={deltaMutation.isPending}
                  onClick={() => deltaMutation.mutate()}
                >
                  <IconRefresh size={14} className="mr-1.5" />
                  Sincronizar Delta
                </Button>
              )}
              {canRevert && !confirmRevert && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setConfirmRevert(true)}
                >
                  <IconArrowBackUp size={14} className="mr-1.5 text-destructive" />
                  Reverter Importação
                </Button>
              )}
              {job.status !== "completed" &&
                job.status !== "completed_with_errors" &&
                job.status !== "cancelled" &&
                job.status !== "reverted" && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={cancelMutation.isPending}
                    onClick={() => cancelMutation.mutate()}
                  >
                    <IconX size={14} className="mr-1.5 text-destructive" />
                    Cancelar
                  </Button>
                )}
            </div>
            <Button type="button" size="sm" onClick={onClose}>
              Fechar
            </Button>
          </div>
        ) : undefined
      }
    >
      {job && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            <div className="rounded-md border border-border bg-muted/20 p-2.5">
              <div className="text-[11px] text-muted-foreground">Criados</div>
              <div className="text-base font-bold text-emerald-600">{job.created_count}</div>
            </div>
            <div className="rounded-md border border-border bg-muted/20 p-2.5">
              <div className="text-[11px] text-muted-foreground">Atualizados</div>
              <div className="text-base font-bold text-primary">{job.updated_count}</div>
            </div>
            <div className="rounded-md border border-border bg-muted/20 p-2.5">
              <div className="text-[11px] text-muted-foreground">Ignorados</div>
              <div className="text-base font-bold text-foreground">{job.skipped_count}</div>
            </div>
            <div className="rounded-md border border-border bg-muted/20 p-2.5">
              <div className="text-[11px] text-muted-foreground">Falhas</div>
              <div className="text-base font-bold text-destructive">{job.failed_count}</div>
            </div>
          </div>

          {(job.current_stage || job.heartbeat_at) && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-muted/20 px-3 py-2 text-xs text-muted-foreground">
              <span>
                {formatContaAzulJobProgressContext(job) || "Processamento concluído"}
              </span>
              {job.heartbeat_at && (
                <span>
                  Último sinal: {new Date(job.heartbeat_at).toLocaleString("pt-BR")}
                </span>
              )}
            </div>
          )}

          {confirmRevert && (
            <div className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-xs space-y-2">
              <div className="font-semibold text-destructive">
                Confirmar reversão desta importação?
              </div>
              <p className="text-muted-foreground">
                Serão removidos apenas os registros criados por este job que não sofreram alterações ou baixas manuais após a importação.
              </p>
              <div className="flex items-center justify-end gap-2">
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setConfirmRevert(false)}
                >
                  Cancelar
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="destructive"
                  disabled={revertMutation.isPending}
                  onClick={() => revertMutation.mutate()}
                >
                  {revertMutation.isPending ? "Revertendo..." : "Confirmar Reversão"}
                </Button>
              </div>
            </div>
          )}

          {revertResult && (
            <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs space-y-1">
              <div className="font-semibold text-emerald-700 dark:text-emerald-300">
                Importação revertida: {revertResult.total_reverted} registro(s) removido(s)
                {revertResult.skipped_modified_count > 0
                  ? ` · ${revertResult.skipped_modified_count} preservado(s) por edição manual`
                  : ""}.
              </div>
              {revertResult.warnings.map((w, idx) => (
                <div key={idx} className="text-muted-foreground">
                  {w}
                </div>
              ))}
            </div>
          )}

          {actionError && (
            <div className="rounded-md border border-destructive/30 bg-destructive/10 p-3 text-xs text-destructive">
              {actionError}
            </div>
          )}

          {job.last_error && (
            <div className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 p-3 text-xs text-destructive">
              <IconAlertTriangle size={16} className="mt-0.5 shrink-0" />
              <span>{job.last_error}</span>
            </div>
          )}

          {Object.keys(job.stats_by_entity || {}).length > 0 && (
            <DataTableCard tableKey="toolbox-ca-job-stats">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border bg-muted/40 text-[11px] uppercase text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2">Entidade</th>
                    <th className="px-3 py-2 text-right">Criados</th>
                    <th className="px-3 py-2 text-right">Atualizados</th>
                    <th className="px-3 py-2 text-right">Ignorados</th>
                    <th className="px-3 py-2 text-right">Falhas</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {Object.entries(job.stats_by_entity).map(([entity, counts]) => (
                    <tr key={entity}>
                      <td className="px-3 py-2 font-medium text-foreground">
                        {ENTITY_NAMES[entity] || entity}
                      </td>
                      <td className="px-3 py-2 text-right font-mono">{counts.created || 0}</td>
                      <td className="px-3 py-2 text-right font-mono">{counts.updated || 0}</td>
                      <td className="px-3 py-2 text-right font-mono">{counts.skipped || 0}</td>
                      <td className="px-3 py-2 text-right font-mono text-destructive">
                        {counts.failed || 0}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </DataTableCard>
          )}

          <div className="space-y-2">
            <div className="text-xs font-semibold text-foreground">
              Itens ignorados ou com falha ({errors.length})
            </div>
            {errors.length === 0 ? (
              <EmptyState
                title="Sem erros registrados"
                description="Todos os itens processados até o momento foram concluídos sem falhas."
              />
            ) : (
              <DataTableCard tableKey="toolbox-ca-job-errors">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/40 text-[11px] uppercase text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2">Entidade</th>
                      <th className="px-3 py-2">Item</th>
                      <th className="px-3 py-2">Status</th>
                      <th className="px-3 py-2">Detalhe</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {errors.map((err) => (
                      <tr key={err.id}>
                        <td className="px-3 py-2 text-muted-foreground">
                          {ENTITY_NAMES[err.entity_type] || err.entity_type}
                        </td>
                        <td className="px-3 py-2 font-medium text-foreground">
                          {err.display_label || err.external_id}
                        </td>
                        <td className="px-3 py-2">
                          <StatusBadge
                            variant={err.status === "failed" ? "danger" : "neutral"}
                            dot
                          >
                            {err.status === "failed" ? "Falhou" : "Ignorado"}
                          </StatusBadge>
                        </td>
                        <td className="px-3 py-2 text-muted-foreground">
                          {err.error_message || "--"}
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
    </Modal>
  );
};
