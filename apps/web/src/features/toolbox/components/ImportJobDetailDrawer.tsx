import React, { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconAlertTriangle,
  IconClock,
  IconPlayerPause,
  IconPlayerPlay,
  IconRefresh,
  IconSearch,
  IconX,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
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

type ErrorKindFilter = "all" | "failed" | "skipped_too_large";

const STATUS_META: Record<string, { label: string; variant: StatusBadgeVariant }> = {
  pending: { label: "Na fila", variant: "info" },
  running: { label: "Importando", variant: "primary" },
  paused: { label: "Pausado", variant: "warning" },
  completed: { label: "Concluído", variant: "success" },
  completed_with_errors: { label: "Concluído c/ ressalvas", variant: "warning" },
  failed: { label: "Falhou", variant: "danger" },
  cancelled: { label: "Cancelado", variant: "neutral" },
};

function formatErrorDateTime(iso?: string | null): string {
  if (!iso) return "--";
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return "--";
  return parsed.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function hasDistinctRetryTimestamp(createdAt?: string | null, updatedAt?: string | null): boolean {
  if (!createdAt || !updatedAt) return false;
  const cMs = new Date(createdAt).getTime();
  const uMs = new Date(updatedAt).getTime();
  if (Number.isNaN(cMs) || Number.isNaN(uMs)) return false;
  return Math.abs(uMs - cMs) > 60_000;
}

export const ImportJobDetailDrawer: React.FC<ImportJobDetailDrawerProps> = ({
  workspaceId,
  jobId,
  onClose,
}) => {
  const queryClient = useQueryClient();
  const [searchTerm, setSearchTerm] = useState("");
  const [kindFilter, setKindFilter] = useState<ErrorKindFilter>("all");

  useEffect(() => {
    setSearchTerm("");
    setKindFilter("all");
  }, [jobId]);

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
    queryFn: () => toolboxApi.listJobErrors(workspaceId, jobId!, 200),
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
  const errors = useMemo(
    () => (Array.isArray(errorsQuery.data) ? errorsQuery.data : []),
    [errorsQuery.data]
  );

  const filteredErrors = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return errors.filter((item) => {
      if (kindFilter !== "all" && item.status !== kindFilter) {
        return false;
      }
      if (!q) return true;
      const dateStr = formatErrorDateTime(item.updated_at || item.created_at).toLowerCase();
      return (
        (item.subject || "").toLowerCase().includes(q) ||
        item.external_key.toLowerCase().includes(q) ||
        (item.error_message || "").toLowerCase().includes(q) ||
        dateStr.includes(q)
      );
    });
  }, [errors, kindFilter, searchTerm]);

  const totalPendingErrors = job ? Number(job.failed_count || 0) + Number(job.skipped_count || 0) : 0;
  const isCooldownNotice = Boolean(
    job && job.status === "running" && job.last_error && job.last_error.startsWith("Aguardando ")
  );
  const meta = STATUS_META[job?.status || "pending"] || {
    label: job?.status || "",
    variant: "neutral",
  };

  return (
    <Modal
      open={Boolean(jobId)}
      onClose={onClose}
      size="xl"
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
          <div className="rounded-lg border border-border bg-muted/20 p-4 space-y-2.5">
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
            <div className="grid grid-cols-2 gap-3 pt-1 text-xs sm:grid-cols-4">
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
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-border/60 pt-2 text-[11px] text-muted-foreground">
              <span className="inline-flex items-center gap-1">
                <IconClock size={13} stroke={1.75} />
                Início: {formatErrorDateTime(job.started_at || job.created_at)}
              </span>
              <span>
                Última atividade: {formatErrorDateTime(job.heartbeat_at || job.updated_at)}
              </span>
              {job.finished_at && (
                <span>Término: {formatErrorDateTime(job.finished_at)}</span>
              )}
            </div>
          </div>

          {job.last_error && (
            <div
              className={
                isCooldownNotice
                  ? "flex items-start gap-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300"
                  : "flex items-start gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
              }
            >
              <IconAlertTriangle size={16} className="mt-0.5 shrink-0" />
              <span>{job.last_error}</span>
            </div>
          )}

          <div className="space-y-2.5">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Mensagens com erro ou ignoradas ({filteredErrors.length})
              </h3>
              {totalPendingErrors > errors.length && (
                <span className="text-[11px] text-muted-foreground">
                  Exibindo as {errors.length} ocorrências mais recentes de{" "}
                  {totalPendingErrors.toLocaleString("pt-BR")}
                </span>
              )}
            </div>

            {errors.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <ClearableInput
                  containerClassName="flex-1 min-w-[220px]"
                  className="h-8 text-xs"
                  leftIcon={<IconSearch size={14} stroke={1.75} />}
                  placeholder="Filtrar por assunto, chave, motivo ou data..."
                  value={searchTerm}
                  onChange={(e) => setSearchTerm(e.target.value)}
                  onClear={() => setSearchTerm("")}
                />
                <div className="flex items-center rounded-md border border-border bg-muted/30 p-0.5 text-[11px]">
                  {(
                    [
                      { id: "all", label: "Todos" },
                      { id: "failed", label: "Falhas" },
                      { id: "skipped_too_large", label: "Acima do limite" },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setKindFilter(opt.id)}
                      className={`rounded px-2.5 py-1 font-medium transition-colors ${
                        kindFilter === opt.id
                          ? "bg-background text-foreground shadow-2xs"
                          : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {errors.length === 0 ? (
              <EmptyState
                title="Sem falhas registradas"
                description="Nenhuma mensagem apresentou erro ou excedeu o limite nesta execução."
              />
            ) : filteredErrors.length === 0 ? (
              <EmptyState
                title="Nenhuma ocorrência encontrada"
                description="Ajuste o filtro ou limpe a busca para visualizar as mensagens com erro."
              />
            ) : (
              <DataTableCard tableKey="toolbox-job-errors">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/40 text-[11px] uppercase text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2 whitespace-nowrap">Data do Erro</th>
                      <th className="px-3 py-2">Assunto / Chave</th>
                      <th className="px-3 py-2">Motivo</th>
                      <th className="px-3 py-2 text-right whitespace-nowrap">Tamanho</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {filteredErrors.map((item) => {
                      const mainDate = formatErrorDateTime(item.updated_at || item.created_at);
                      const showFirstAttempt = hasDistinctRetryTimestamp(
                        item.created_at,
                        item.updated_at
                      );
                      return (
                        <tr key={item.id} className="hover:bg-muted/30">
                          <td className="px-3 py-2 whitespace-nowrap align-top">
                            <div className="font-mono text-[11px] text-foreground">{mainDate}</div>
                            {showFirstAttempt && (
                              <div className="font-mono text-[10px] text-muted-foreground">
                                1ª: {formatErrorDateTime(item.created_at)}
                              </div>
                            )}
                          </td>
                          <td className="px-3 py-2 font-medium text-foreground align-top">
                            <div
                              className="max-w-md truncate"
                              title={item.subject || item.external_key}
                            >
                              {item.subject || "(Sem assunto)"}
                            </div>
                            <div className="text-[11px] font-normal text-muted-foreground">
                              {item.external_key}
                            </div>
                          </td>
                          <td className="px-3 py-2 text-muted-foreground align-top">
                            {item.error_message ||
                              (item.status === "skipped_too_large"
                                ? "Acima do limite de tamanho configurado"
                                : item.status)}
                          </td>
                          <td className="px-3 py-2 text-right whitespace-nowrap text-muted-foreground align-top">
                            {formatBytesCompact(item.size_bytes)}
                          </td>
                        </tr>
                      );
                    })}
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
