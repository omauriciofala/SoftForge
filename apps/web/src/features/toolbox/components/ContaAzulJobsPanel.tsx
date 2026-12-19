import React, { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconAlertTriangle,
  IconBuildingBank,
  IconCheck,
  IconEye,
  IconLoader2,
  IconPlayerPause,
  IconPlayerPlay,
  IconRefresh,
  IconX,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/page-header";
import { StatusBadge, type StatusBadgeVariant } from "@/components/ui/status-badge";
import {
  formatContaAzulJobProgressContext,
  getToolboxErrorMessage,
  resolveContaAzulCapabilities,
  toolboxApi,
  toolboxKeys,
} from "../toolboxApi";
import { ContaAzulJobDetailDrawer } from "./ContaAzulJobDetailDrawer";

interface ContaAzulJobsPanelProps {
  workspaceId: string;
}

const JOB_STATUS_BADGE: Record<string, { label: string; variant: StatusBadgeVariant }> = {
  pending: { label: "Na fila", variant: "info" },
  running: { label: "Importando", variant: "primary" },
  paused: { label: "Pausado", variant: "warning" },
  completed: { label: "Concluído", variant: "success" },
  completed_with_errors: { label: "Concluído c/ ressalvas", variant: "warning" },
  failed: { label: "Falhou", variant: "danger" },
  cancelled: { label: "Cancelado", variant: "neutral" },
  reverted: { label: "Revertido", variant: "neutral" },
};

export const ContaAzulJobsPanel: React.FC<ContaAzulJobsPanelProps> = ({ workspaceId }) => {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [statusTab, setStatusTab] = useState("all");
  const [detailJobId, setDetailJobId] = useState<string | null>(null);

  const jobsQuery = useQuery({
    queryKey: toolboxKeys.contaAzulJobs(workspaceId),
    queryFn: () => toolboxApi.listContaAzulJobs(workspaceId),
    enabled: Boolean(workspaceId),
    refetchInterval: (query) => {
      const list = Array.isArray(query.state.data) ? query.state.data : [];
      const hasActive = list.some((j) => j.status === "pending" || j.status === "running");
      return hasActive ? 3000 : false;
    },
  });

  const oauthCfgQuery = useQuery({
    queryKey: toolboxKeys.contaAzulOAuthConfig(workspaceId),
    queryFn: () => toolboxApi.getContaAzulOAuthConfig(workspaceId),
    enabled: Boolean(workspaceId),
  });

  const validOAuthCfg =
    oauthCfgQuery.data &&
    !Array.isArray(oauthCfgQuery.data) &&
    typeof oauthCfgQuery.data === "object" &&
    "redirect_uri" in oauthCfgQuery.data
      ? oauthCfgQuery.data
      : null;
  const integrationDisabled = Boolean(validOAuthCfg && validOAuthCfg.is_enabled === false);
  const caps = resolveContaAzulCapabilities(validOAuthCfg?.capabilities);

  const invalidate = () =>
    queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulJobs(workspaceId) });

  const pauseMutation = useMutation({
    mutationFn: (jobId: string) => toolboxApi.pauseContaAzulJob(workspaceId, jobId),
    onSuccess: invalidate,
  });
  const resumeMutation = useMutation({
    mutationFn: (jobId: string) => toolboxApi.resumeContaAzulJob(workspaceId, jobId),
    onSuccess: invalidate,
  });
  const cancelMutation = useMutation({
    mutationFn: (jobId: string) => toolboxApi.cancelContaAzulJob(workspaceId, jobId),
    onSuccess: invalidate,
  });
  const deltaMutation = useMutation({
    mutationFn: (jobId: string) => toolboxApi.deltaSyncContaAzulJob(workspaceId, jobId),
    onSuccess: invalidate,
  });

  const jobs = useMemo(
    () => (Array.isArray(jobsQuery.data) ? jobsQuery.data : []),
    [jobsQuery.data]
  );

  const stats = useMemo(() => {
    let running = 0;
    let completed = 0;
    let imported = 0;
    let failed = 0;
    for (const j of jobs) {
      if (j.status === "pending" || j.status === "running") running += 1;
      if (j.status === "completed" || j.status === "completed_with_errors") completed += 1;
      imported += (j.created_count || 0) + (j.updated_count || 0);
      failed += j.failed_count || 0;
    }
    return { running, completed, imported, failed };
  }, [jobs]);

  const filteredJobs = useMemo(() => {
    const q = search.trim().toLowerCase();
    return jobs.filter((job) => {
      if (statusTab === "active" && job.status !== "pending" && job.status !== "running") {
        return false;
      }
      if (
        statusTab === "done" &&
        job.status !== "completed" &&
        job.status !== "completed_with_errors"
      ) {
        return false;
      }
      if (!q) return true;
      return (
        (job.connection_name || "").toLowerCase().includes(q) ||
        (job.current_stage || "").toLowerCase().includes(q)
      );
    });
  }, [jobs, search, statusTab]);

  return (
    <div className="space-y-4">
      <KpiGrid cols={4}>
        <KpiCard
          label="Em Andamento"
          value={stats.running}
          variant="info"
          icon={<IconLoader2 size={18} stroke={1.75} />}
        />
        <KpiCard
          label="Concluídas"
          value={stats.completed}
          variant="success"
          icon={<IconCheck size={18} stroke={1.75} />}
        />
        <KpiCard
          label="Registros Importados"
          value={stats.imported.toLocaleString("pt-BR")}
          variant="default"
          icon={<IconBuildingBank size={18} stroke={1.75} />}
        />
        <KpiCard
          label="Itens c/ Falha"
          value={stats.failed.toLocaleString("pt-BR")}
          variant={stats.failed > 0 ? "danger" : "default"}
          icon={<IconAlertTriangle size={18} stroke={1.75} />}
        />
      </KpiGrid>

      <ListingFilters
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Filtrar por conexão Conta Azul ou etapa..."
        tabs={[
          { id: "all", label: "Todas", count: jobs.length },
          { id: "active", label: "Em execução", count: stats.running },
          { id: "done", label: "Concluídas", count: stats.completed },
        ]}
        activeTab={statusTab}
        onTabChange={setStatusTab}
      />

      {jobsQuery.isError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2.5 text-xs text-destructive"
        >
          <div className="flex items-center gap-2">
            <IconAlertTriangle size={16} className="shrink-0" />
            <span>
              {getToolboxErrorMessage(
                jobsQuery.error,
                "Não foi possível carregar as importações do Conta Azul."
              )}
            </span>
          </div>
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => jobsQuery.refetch()}
          >
            Tentar novamente
          </Button>
        </div>
      )}

      {!jobsQuery.isError && filteredJobs.length === 0 ? (
        <EmptyState
          title="Nenhuma migração Conta Azul encontrada"
          description="Clique em 'Nova Importação Conta Azul' para conectar sua empresa via OAuth 2.0 e migrar Pessoas e Finanças."
        />
      ) : jobsQuery.isError && filteredJobs.length === 0 ? null : (
        <DataTableCard tableKey="toolbox-conta-azul-jobs">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border bg-muted/40 text-[11px] uppercase text-muted-foreground">
              <tr>
                <th className="px-4 py-2.5">Conexão & Etapa</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Progresso</th>
                <th className="px-4 py-2.5 text-right">Resumo</th>
                <th className="px-4 py-2.5 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filteredJobs.map((job) => {
                const stMeta = JOB_STATUS_BADGE[job.status] || {
                  label: job.status,
                  variant: "neutral" as StatusBadgeVariant,
                };
                const canPause = job.status === "pending" || job.status === "running";
                const canResume =
                  (job.status === "paused" || job.status === "failed") &&
                  !integrationDisabled &&
                  caps.allow_import;
                const canDelta =
                  job.status !== "pending" &&
                  job.status !== "running" &&
                  job.status !== "reverted" &&
                  !integrationDisabled &&
                  caps.allow_delta_sync;
                const canCancel =
                  job.status !== "completed" &&
                  job.status !== "completed_with_errors" &&
                  job.status !== "cancelled" &&
                  job.status !== "reverted";

                return (
                  <tr key={job.id} className="hover:bg-muted/30">
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => setDetailJobId(job.id)}
                        className="text-left font-medium text-foreground hover:text-primary"
                      >
                        {job.connection_name || "Empresa Conta Azul"}
                      </button>
                      <div className="text-[11px] text-muted-foreground">
                        Execução #{job.runs_count}
                        {(() => {
                          const stageCtx = formatContaAzulJobProgressContext(job);
                          return stageCtx ? ` · ${stageCtx}` : "";
                        })()}
                      </div>
                      {job.last_error && (
                        <div
                          className="mt-1 max-w-[380px] truncate text-[11px] text-destructive"
                          title={job.last_error}
                        >
                          {job.last_error}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge variant={stMeta.variant} dot>
                        {stMeta.label}
                      </StatusBadge>
                    </td>
                    <td className="px-4 py-3 min-w-[180px]">
                      <div className="flex items-center justify-between text-[11px] text-muted-foreground mb-1">
                        <span>
                          {job.processed_count.toLocaleString("pt-BR")}
                          {job.total_discovered > 0
                            ? ` / ${job.total_discovered.toLocaleString("pt-BR")}`
                            : ""}
                          {job.failed_count > 0 ? ` (${job.failed_count} falhas)` : ""}
                        </span>
                        <span className="font-medium text-foreground">
                          {job.progress_percent.toFixed(0)}%
                        </span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                        <div
                          className="h-full bg-primary transition-all duration-300"
                          style={{
                            width: `${Math.max(
                              job.status === "pending" ? 4 : 2,
                              Math.min(100, job.progress_percent)
                            )}%`,
                          }}
                        />
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right text-[11px] text-muted-foreground whitespace-nowrap">
                      +{job.created_count} novos · {job.updated_count} atual. · {job.skipped_count} ign.
                    </td>
                    <td className="px-4 py-3 text-right">
                      <ActionMenu>
                        <ActionMenuItem
                          icon={<IconEye size={14} />}
                          label="Detalhes & Erros"
                          onClick={() => setDetailJobId(job.id)}
                        />
                        {canPause && (
                          <ActionMenuItem
                            icon={<IconPlayerPause size={14} />}
                            label="Pausar"
                            onClick={() => pauseMutation.mutate(job.id)}
                          />
                        )}
                        {canResume && (
                          <ActionMenuItem
                            icon={<IconPlayerPlay size={14} />}
                            label="Retomar"
                            onClick={() => resumeMutation.mutate(job.id)}
                          />
                        )}
                        {canDelta && (
                          <ActionMenuItem
                            icon={<IconRefresh size={14} />}
                            label="Sincronizar Delta"
                            onClick={() => deltaMutation.mutate(job.id)}
                          />
                        )}
                        {canCancel && (
                          <>
                            <ActionMenuDivider />
                            <ActionMenuItem
                              icon={<IconX size={14} />}
                              label="Cancelar"
                              variant="danger"
                              onClick={() => cancelMutation.mutate(job.id)}
                            />
                          </>
                        )}
                      </ActionMenu>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </DataTableCard>
      )}

      <ContaAzulJobDetailDrawer
        workspaceId={workspaceId}
        jobId={detailJobId}
        onClose={() => setDetailJobId(null)}
      />
    </div>
  );
};
