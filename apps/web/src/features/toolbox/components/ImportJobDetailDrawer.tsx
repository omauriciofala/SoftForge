import React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconAlertTriangle,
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
  formatBytesCompact,
  formatProviderLabel,
  toolboxApi,
  toolboxKeys,
  type ToolboxMailImportJob,
} from "../toolboxApi";

interface ImportJobDetailDrawerProps {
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
};

export const ImportJobDetailDrawer: React.FC<ImportJobDetailDrawerProps> = ({
  workspaceId,
  jobId,
  onClose,
}) => {
  const queryClient = useQueryClient();

  const jobQuery = useQuery({
    queryKey: toolboxKeys.jobDetail(workspaceId, jobId || ""),
    queryFn: () => toolboxApi.getJob(workspaceId, jobId!),
    enabled: Boolean(workspaceId && jobId),
    refetchInterval: (query) => {
      const st = (query.state.data as ToolboxMailImportJob | undefined)?.status;
      return st === "pending" || st === "running" ? 3000 : false;
    },
  });

  const errorsQuery = useQuery({
    queryKey: toolboxKeys.jobErrors(workspaceId, jobId || ""),
    queryFn: () => toolboxApi.listJobErrors(workspaceId, jobId!),
    enabled: Boolean(workspaceId && jobId),
    refetchInterval: () => {
      const st = jobQuery.data?.status;
      return st === "pending" || st === "running" ? 5000 : false;
    },
  });

  const invalidateAll = () => {
    if (!jobId) return;
    queryClient.invalidateQueries({ queryKey: toolboxKeys.jobs(workspaceId) });
    queryClient.invalidateQueries({ queryKey: toolboxKeys.jobDetail(workspaceId, jobId) });
    queryClient.invalidateQueries({ queryKey: toolboxKeys.jobErrors(workspaceId, jobId) });
  };

  const pauseMutation = useMutation({
    mutationFn: () => toolboxApi.pauseJob(workspaceId, jobId!),
    onSuccess: invalidateAll,
  });
  const resumeMutation = useMutation({
    mutationFn: () => toolboxApi.resumeJob(workspaceId, jobId!),
    onSuccess: invalidateAll,
  });
  const cancelMutation = useMutation({
    mutationFn: () => toolboxApi.cancelJob(workspaceId, jobId!),
    onSuccess: invalidateAll,
  });
  const deltaMutation = useMutation({
    mutationFn: () => toolboxApi.deltaSyncJob(workspaceId, jobId!),
    onSuccess: invalidateAll,
  });

  const job = jobQuery.data;
  const errors = Array.isArray(errorsQuery.data) ? errorsQuery.data : [];
  const meta = STATUS_META[job?.status || "pending"] || { label: job?.status || "", variant: "neutral" };

  return (
    <Modal
      open={Boolean(jobId)}
      onClose={onClose}
      size="lg"
      title={job ? `${job.source_email} → ${job.target_email}` : "Detalhes da Importação"}
      subtitle={job ? `${formatProviderLabel(job.provider)} · Execução #${job.runs_count}` : undefined}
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
              {(job.status === "paused" || job.status === "failed") && (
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
              {job.status !== "pending" && job.status !== "running" && (
                <Button
                  type="button"
                  size="sm"
                  disabled={deltaMutation.isPending}
                  onClick={() => deltaMutation.mutate()}
                >
                  <IconRefresh size={14} className="mr-1.5" />
                  Sincronizar Delta
                </Button>
              )}
              {job.status !== "completed" &&
                job.status !== "completed_with_errors" &&
                job.status !== "cancelled" && (
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    disabled={cancelMutation.isPending}
                    onClick={() => cancelMutation.mutate()}
                  >
                    <IconX size={14} className="mr-1.5" />
                    Cancelar
                  </Button>
                )}
            </div>
            <Button type="button" size="sm" variant="ghost" onClick={onClose}>
              Fechar
            </Button>
          </div>
        ) : undefined
      }
    >
      {job ? (
        <div className="space-y-4">
          <div className="rounded-lg border border-border bg-muted/20 p-4 space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-foreground">
                {job.current_folder ? `Pasta atual: ${job.current_folder}` : "Progresso geral"}
              </span>
              <span className="font-semibold text-foreground">{job.progress_percent.toFixed(1)}%</span>
            </div>
            <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
              <div
                className="h-full bg-primary transition-all duration-300"
                style={{ width: `${Math.max(2, Math.min(100, job.progress_percent))}%` }}
              />
            </div>
            <div className="grid grid-cols-2 gap-3 pt-2 text-xs sm:grid-cols-4">
              <div>
                <p className="text-[11px] text-muted-foreground">Importados</p>
                <p className="font-semibold text-foreground">
                  {job.imported_count.toLocaleString("pt-BR")}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground">Ignorados</p>
                <p className="font-semibold text-foreground">
                  {job.skipped_count.toLocaleString("pt-BR")}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground">Falhas</p>
                <p className="font-semibold text-destructive">
                  {job.failed_count.toLocaleString("pt-BR")}
                </p>
              </div>
              <div>
                <p className="text-[11px] text-muted-foreground">Volume</p>
                <p className="font-semibold text-foreground">
                  {formatBytesCompact(job.bytes_imported)}
                </p>
              </div>
            </div>
          </div>

          {job.last_error && (
            <div className="flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              <IconAlertTriangle size={16} className="mt-0.5 shrink-0" />
              <span>{job.last_error}</span>
            </div>
          )}

          <div className="space-y-2">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Mensagens com erro ou ignoradas ({errors.length})
            </h3>
            {errors.length === 0 ? (
              <EmptyState
                title="Sem falhas registradas"
                description="Nenhuma mensagem apresentou erro ou excedeu o limite nesta execução."
              />
            ) : (
              <DataTableCard tableKey="toolbox-job-errors">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/40 text-[11px] uppercase text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2">Assunto / Chave</th>
                      <th className="px-3 py-2">Motivo</th>
                      <th className="px-3 py-2 text-right">Tamanho</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {errors.map((item) => (
                      <tr key={item.id} className="hover:bg-muted/30">
                        <td className="px-3 py-2 font-medium text-foreground">
                          <div className="max-w-xs truncate">{item.subject || item.external_key}</div>
                          <div className="text-[11px] text-muted-foreground">{item.external_key}</div>
                        </td>
                        <td className="px-3 py-2 text-muted-foreground">
                          {item.error_message || item.status}
                        </td>
                        <td className="px-3 py-2 text-right text-muted-foreground">
                          {formatBytesCompact(item.size_bytes)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </DataTableCard>
            )}
          </div>
        </div>
      ) : (
        <p className="text-xs text-muted-foreground">Carregando detalhes do job...</p>
      )}
    </Modal>
  );
};
