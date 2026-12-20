import React, { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  IconAlertTriangle,
  IconCheck,
  IconClock,
  IconExternalLink,
  IconFileZip,
  IconLink,
  IconPaperclip,
  IconRefresh,
  IconUpload,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { StatusBadge, type StatusBadgeVariant } from "@/components/ui/status-badge";
import {
  getToolboxErrorMessage,
  toolboxApi,
  toolboxKeys,
  type ToolboxContaAzulAttachmentsUploadResponse,
  type ToolboxErpAttachment,
  type ToolboxErpConnection,
} from "../toolboxApi";

interface ContaAzulAttachmentsPanelProps {
  workspaceId: string;
  connections: ToolboxErpConnection[];
  integrationActive: boolean;
  allowImport: boolean;
}

const ATTACHMENT_STATUS_BADGE: Record<
  string,
  { label: string; variant: StatusBadgeVariant }
> = {
  linked: { label: "Vinculado no Storage", variant: "success" },
  pending_file: { label: "Aguardando arquivo", variant: "warning" },
  external_link: { label: "Link externo", variant: "info" },
  download_failed: { label: "Falha no download", variant: "danger" },
};

export const ContaAzulAttachmentsPanel: React.FC<ContaAzulAttachmentsPanelProps> = ({
  workspaceId,
  connections,
  integrationActive,
  allowImport,
}) => {
  const queryClient = useQueryClient();
  const [statusTab, setStatusTab] = useState("all");
  const [search, setSearch] = useState("");
  const [selectedConnId, setSelectedConnId] = useState<string>(connections[0]?.id || "");
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [uploadReport, setUploadReport] =
    useState<ToolboxContaAzulAttachmentsUploadResponse | null>(null);
  const [targetSingleAttachmentId, setTargetSingleAttachmentId] = useState<string | null>(null);

  const archiveInputRef = useRef<HTMLInputElement | null>(null);
  const singleInputRef = useRef<HTMLInputElement | null>(null);

  const effectiveConnId = useMemo(() => {
    if (selectedConnId && connections.some((c) => c.id === selectedConnId)) {
      return selectedConnId;
    }
    return connections[0]?.id || "";
  }, [connections, selectedConnId]);

  const queryFilterKey = `${statusTab}:${search.trim()}`;
  const listQuery = useQuery({
    queryKey: toolboxKeys.contaAzulAttachments(workspaceId, queryFilterKey),
    queryFn: () =>
      toolboxApi.listContaAzulAttachments(workspaceId, {
        status: statusTab,
        q: search.trim() || undefined,
        limit: 100,
        offset: 0,
      }),
    enabled: Boolean(workspaceId),
    refetchInterval: (query) => {
      const hasActive = Boolean(query.state.data?.summary?.active_sync_job_id);
      return hasActive ? 3000 : false;
    },
  });

  const activeSyncJobId = listQuery.data?.summary?.active_sync_job_id || null;
  const activeJobQuery = useQuery({
    queryKey: toolboxKeys.contaAzulJobDetail(workspaceId, activeSyncJobId || ""),
    queryFn: () => toolboxApi.getContaAzulJob(workspaceId, activeSyncJobId!),
    enabled: Boolean(workspaceId && activeSyncJobId),
    refetchInterval: 3000,
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: [...toolboxKeys.all(workspaceId), "ca-attachments"] });
    queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulAttachmentsSummary(workspaceId) });
    queryClient.invalidateQueries({ queryKey: toolboxKeys.contaAzulJobs(workspaceId) });
  };

  const syncMutation = useMutation({
    mutationFn: () =>
      toolboxApi.syncContaAzulAttachments(workspaceId, {
        connection_id: effectiveConnId,
      }),
    onSuccess: () => {
      setErrorMsg(null);
      setFeedbackMsg(
        "Sincronização de anexos via API v2 iniciada em segundo plano. Acompanhe o progresso abaixo."
      );
      invalidateAll();
    },
    onError: (err) => {
      setFeedbackMsg(null);
      setErrorMsg(
        getToolboxErrorMessage(err, "Não foi possível iniciar a sincronização de anexos.")
      );
    },
  });

  const archiveMutation = useMutation({
    mutationFn: (files: File[]) => toolboxApi.uploadContaAzulAttachmentsArchive(workspaceId, files),
    onSuccess: (report) => {
      setErrorMsg(null);
      setUploadReport(report);
      setFeedbackMsg(
        `Importação processada: ${report.linked_attachments_count} anexo(s) vinculado(s) a lançamentos.`
      );
      invalidateAll();
    },
    onError: (err) => {
      setFeedbackMsg(null);
      setErrorMsg(
        getToolboxErrorMessage(err, "Falha ao processar o arquivo ZIP / anexos enviados.")
      );
    },
  });

  const singleUploadMutation = useMutation({
    mutationFn: ({ attachmentId, file }: { attachmentId: string; file: File }) =>
      toolboxApi.uploadSingleContaAzulAttachment(workspaceId, attachmentId, file),
    onSuccess: (updated) => {
      setErrorMsg(null);
      setFeedbackMsg(`Arquivo '${updated.filename}' vinculado com sucesso ao lançamento.`);
      setTargetSingleAttachmentId(null);
      invalidateAll();
    },
    onError: (err) => {
      setFeedbackMsg(null);
      setTargetSingleAttachmentId(null);
      setErrorMsg(getToolboxErrorMessage(err, "Falha ao enviar arquivo para o anexo."));
    },
  });

  const connOptions: SearchableOption[] = useMemo(
    () =>
      connections.map((c) => ({
        value: c.id,
        label: c.company_name ? `${c.name} (${c.company_name})` : c.name,
      })),
    [connections]
  );

  const summary = listQuery.data?.summary || {
    total: 0,
    linked: 0,
    pending_file: 0,
    external_link: 0,
    download_failed: 0,
    entries_with_pending: 0,
    active_sync_job_id: null,
  };
  const items: ToolboxErpAttachment[] = Array.isArray(listQuery.data?.items)
    ? listQuery.data.items
    : [];
  const pendingTotal = summary.pending_file + summary.download_failed;

  const handleArchiveSelect = (event: React.ChangeEvent<HTMLInputElement>) => {
    const picked = Array.from(event.target.files || []);
    event.target.value = "";
    if (picked.length === 0) return;
    archiveMutation.mutate(picked);
  };

  const handleSingleFileSelect = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || !targetSingleAttachmentId) return;
    singleUploadMutation.mutate({ attachmentId: targetSingleAttachmentId, file });
  };

  const triggerSingleUpload = (attachmentId: string) => {
    setTargetSingleAttachmentId(attachmentId);
    singleInputRef.current?.click();
  };

  return (
    <div className="space-y-4">
      <KpiGrid cols={4}>
        <KpiCard
          label="Total Catalogados"
          value={summary.total.toLocaleString("pt-BR")}
          variant="default"
          icon={<IconPaperclip size={18} stroke={1.75} />}
        />
        <KpiCard
          label="Vinculados no Storage"
          value={summary.linked.toLocaleString("pt-BR")}
          variant="success"
          icon={<IconCheck size={18} stroke={1.75} />}
        />
        <KpiCard
          label="Pendentes de Arquivo"
          value={pendingTotal.toLocaleString("pt-BR")}
          variant={pendingTotal > 0 ? "warning" : "default"}
          icon={<IconClock size={18} stroke={1.75} />}
        />
        <KpiCard
          label="Links Externos"
          value={summary.external_link.toLocaleString("pt-BR")}
          variant="info"
          icon={<IconLink size={18} stroke={1.75} />}
        />
      </KpiGrid>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-border bg-card p-4 space-y-3">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-foreground">
                1. Sincronizar Metadados (API v2)
              </h3>
              <p className="text-xs text-muted-foreground mt-0.5">
                Varre parcelas e baixas dos lançamentos importados sem alterar valores ou saldos e
                baixa links externos disponíveis.
              </p>
            </div>
          </div>

          {connections.length > 1 && (
            <SearchableSelect
              options={connOptions}
              value={effectiveConnId}
              onChange={setSelectedConnId}
              placeholder="Selecione a conexão Conta Azul..."
            />
          )}

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              disabled={
                !integrationActive ||
                !allowImport ||
                !effectiveConnId ||
                syncMutation.isPending ||
                Boolean(activeSyncJobId)
              }
              data-testid="conta-azul-sync-attachments-btn"
              onClick={() => syncMutation.mutate()}
            >
              <IconRefresh size={14} className="mr-1.5" />
              {syncMutation.isPending
                ? "Iniciando..."
                : activeSyncJobId
                  ? "Sincronização em andamento..."
                  : "Sincronizar Anexos (API v2)"}
            </Button>

            {activeSyncJobId && activeJobQuery.data && (
              <span className="text-xs text-muted-foreground">
                {activeJobQuery.data.processed_count.toLocaleString("pt-BR")}
                {activeJobQuery.data.total_discovered > 0
                  ? ` / ${activeJobQuery.data.total_discovered.toLocaleString("pt-BR")}`
                  : ""}{" "}
                lançamentos verificados ({activeJobQuery.data.progress_percent.toFixed(0)}%)
              </span>
            )}
          </div>
        </div>

        <div className="rounded-lg border border-border bg-card p-4 space-y-3">
          <div>
            <h3 className="text-sm font-semibold text-foreground">
              2. Importar ZIP ou Arquivos Exportados
            </h3>
            <p className="text-xs text-muted-foreground mt-0.5">
              A API v2 do Conta Azul não libera download direto de arquivos físicos. Envie o ZIP
              exportado do Conta Azul para casar automaticamente com os lançamentos no Storage.
            </p>
          </div>

          <input
            ref={archiveInputRef}
            type="file"
            multiple
            accept=".zip,.pdf,.jpg,.jpeg,.png,.xml,.xlsx,.docx,.csv,.txt"
            className="hidden"
            data-testid="conta-azul-archive-input"
            onChange={handleArchiveSelect}
          />
          <input
            ref={singleInputRef}
            type="file"
            accept=".pdf,.jpg,.jpeg,.png,.xml,.xlsx,.docx,.csv,.txt"
            className="hidden"
            data-testid="conta-azul-single-attachment-input"
            onChange={handleSingleFileSelect}
          />

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={!integrationActive || archiveMutation.isPending}
              data-testid="conta-azul-upload-archive-btn"
              onClick={() => archiveInputRef.current?.click()}
            >
              <IconFileZip size={14} className="mr-1.5" />
              {archiveMutation.isPending ? "Processando arquivos..." : "Enviar ZIP ou Arquivos"}
            </Button>
          </div>
        </div>
      </div>

      {feedbackMsg && (
        <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-foreground">
          {feedbackMsg}
        </div>
      )}

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
        >
          <IconAlertTriangle size={15} className="shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {uploadReport && (
        <div
          data-testid="conta-azul-upload-report"
          className="rounded-md border border-border bg-muted/20 p-3 text-xs space-y-2"
        >
          <div className="font-semibold text-foreground">
            Relatório do envio: {uploadReport.processed_files} arquivo(s) lido(s) ·{" "}
            {uploadReport.matched_files} identificado(s) · {uploadReport.linked_attachments_count}{" "}
            anexo(s) vinculado(s)
            {uploadReport.already_linked_count > 0
              ? ` · ${uploadReport.already_linked_count} já vinculado(s)`
              : ""}
          </div>
          {uploadReport.unmatched_files.length > 0 && (
            <div className="text-muted-foreground">
              Não identificados ({uploadReport.unmatched_files.length} — não gravados no Storage):{" "}
              <span className="font-mono text-foreground">
                {uploadReport.unmatched_files.slice(0, 15).join(", ")}
                {uploadReport.unmatched_files.length > 15 ? "..." : ""}
              </span>
            </div>
          )}
          {uploadReport.errors.length > 0 && (
            <div className="text-destructive">
              Alertas: {uploadReport.errors.join(" | ")}
            </div>
          )}
        </div>
      )}

      <ListingFilters
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Filtrar por nome do arquivo ou lançamento..."
        tabs={[
          { id: "all", label: "Todos", count: summary.total },
          { id: "pending", label: "Pendentes", count: pendingTotal },
          { id: "linked", label: "Vinculados", count: summary.linked },
          { id: "external_link", label: "Links", count: summary.external_link },
        ]}
        activeTab={statusTab}
        onTabChange={setStatusTab}
      />

      {listQuery.isError ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2.5 text-xs text-destructive"
        >
          <div className="flex items-center gap-2">
            <IconAlertTriangle size={16} className="shrink-0" />
            <span>
              {getToolboxErrorMessage(
                listQuery.error,
                "Não foi possível carregar o catálogo de anexos do Conta Azul."
              )}
            </span>
          </div>
          <Button type="button" variant="outline" size="sm" onClick={() => listQuery.refetch()}>
            Tentar novamente
          </Button>
        </div>
      ) : items.length === 0 ? (
        <EmptyState
          title="Nenhum anexo catalogado neste filtro"
          description="Clique em 'Sincronizar Anexos (API v2)' para identificar os anexos dos lançamentos importados e envie o ZIP exportado para vincular os arquivos."
        />
      ) : (
        <DataTableCard tableKey="toolbox-conta-azul-attachments">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border bg-muted/40 text-[11px] uppercase text-muted-foreground">
              <tr>
                <th className="px-4 py-2.5">Arquivo & Tipo</th>
                <th className="px-4 py-2.5">Lançamento</th>
                <th className="px-4 py-2.5">Vencimento</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5 text-right">Ações</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {items.map((att) => {
                const stMeta = ATTACHMENT_STATUS_BADGE[att.status] || {
                  label: att.status,
                  variant: "neutral" as StatusBadgeVariant,
                };
                const canUploadUnit =
                  att.status === "pending_file" || att.status === "download_failed";
                return (
                  <tr key={att.id} className="hover:bg-muted/30">
                    <td className="px-4 py-3">
                      <div className="font-medium text-foreground">{att.filename}</div>
                      <div className="text-[11px] text-muted-foreground">
                        {att.source_scope === "baixa" ? "Baixa" : "Parcela"}
                        {att.attachment_type ? ` · ${att.attachment_type}` : ""}
                        {att.description ? ` · ${att.description}` : ""}
                      </div>
                      {att.last_error && (
                        <div
                          className="mt-1 max-w-[360px] truncate text-[11px] text-destructive"
                          title={att.last_error}
                        >
                          {att.last_error}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <div className="text-foreground">
                        {att.entry_description || "Lançamento Financeiro"}
                      </div>
                      <div className="text-[11px] text-muted-foreground">
                        {att.entry_type === "receivable" ? "Contas a Receber" : "Contas a Pagar"}
                      </div>
                    </td>
                    <td className="px-4 py-3 text-muted-foreground whitespace-nowrap">
                      {att.entry_due_date || "—"}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge variant={stMeta.variant} dot>
                        {stMeta.label}
                      </StatusBadge>
                    </td>
                    <td className="px-4 py-3 text-right">
                      <ActionMenu>
                        {canUploadUnit && (
                          <ActionMenuItem
                            icon={<IconUpload size={14} />}
                            label="Enviar arquivo"
                            onClick={() => triggerSingleUpload(att.id)}
                          />
                        )}
                        {att.external_url && (
                          <ActionMenuItem
                            icon={<IconExternalLink size={14} />}
                            label="Abrir link externo"
                            onClick={() =>
                              window.open(att.external_url!, "_blank", "noopener,noreferrer")
                            }
                          />
                        )}
                        {!canUploadUnit && !att.external_url && (
                          <ActionMenuItem
                            icon={<IconUpload size={14} />}
                            label="Substituir arquivo"
                            onClick={() => triggerSingleUpload(att.id)}
                          />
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
    </div>
  );
};
