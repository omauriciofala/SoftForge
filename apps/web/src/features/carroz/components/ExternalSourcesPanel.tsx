import React, { useState } from "react";
import {
  IconBrandWhatsapp,
  IconClipboardText,
  IconExternalLink,
  IconPhoto,
  IconPlayerStop,
  IconPlus,
  IconRefresh,
  IconRobot,
  IconRss,
  IconTrash,
  IconWorldDownload,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { StatusBadge, type StatusBadgeVariant } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import {
  carrozApi,
  formatCurrencyBRL,
  type CarrozExternalAgentProfile,
  type CarrozExternalFeedTestResponse,
  type CarrozExternalSource,
  type CarrozExternalSyncStatus,
} from "../carrozApi";

const SYNC_STATUS_MAP: Record<
  CarrozExternalSyncStatus,
  { label: string; variant: StatusBadgeVariant }
> = {
  pending: { label: "Pendente", variant: "neutral" },
  queued: { label: "Na fila", variant: "info" },
  running: { label: "Captando", variant: "primary" },
  synced: { label: "Sincronizada", variant: "success" },
  blocked_waf: { label: "Bloqueada WAF", variant: "warning" },
  error: { label: "Erro", variant: "danger" },
};

const AGENT_OPTIONS: Array<{ value: CarrozExternalAgentProfile; label: string; subtitle: string }> = [
  { value: "agy", label: "Antigravity (agy)", subtitle: "Padrão recomendado" },
  { value: "claude", label: "Claude Code", subtitle: "CLI Anthropic" },
  { value: "codex", label: "Codex CLI", subtitle: "CLI OpenAI" },
  { value: "opencode", label: "OpenCode", subtitle: "Multi-provider" },
  { value: "hermes", label: "Hermes Agent", subtitle: "Pesquisa e web" },
];

function formatElapsedSince(isoDate?: string | null): string | null {
  if (!isoDate) return null;
  const ts = new Date(isoDate).getTime();
  if (Number.isNaN(ts)) return null;
  const sec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (sec < 60) return `há ${sec}s`;
  const min = Math.floor(sec / 60);
  const rem = sec % 60;
  return rem > 0 ? `há ${min}m${rem}s` : `há ${min}m`;
}

function formatSyncTelemetryLine(src: CarrozExternalSource): string | null {
  if (src.sync_status !== "queued" && src.sync_status !== "running") return null;
  const elapsed = formatElapsedSince(src.sync_started_at || src.updated_at);
  const parts: string[] = [];

  if (src.sync_engine === "worker_http") {
    parts.push("Worker HTTP");
    if (
      typeof src.sync_progress_total === "number" &&
      src.sync_progress_total > 0
    ) {
      parts.push(`${src.sync_progress_current ?? 0}/${src.sync_progress_total} veículos`);
    } else if (src.sync_stage === "fetching_catalog") {
      parts.push("Buscando catálogo");
    } else {
      parts.push(src.sync_status === "queued" ? "Na fila rápida" : "Importando");
    }
  } else {
    parts.push(`Agente ${src.agent_profile || "agy"}`);
    if (src.sync_status === "queued") {
      if (typeof src.queue_position === "number" && src.queue_position > 0) {
        const blocking = src.active_blocking_task_code
          ? ` (aguardando ${src.active_blocking_task_code})`
          : "";
        parts.push(`posição #${src.queue_position}${blocking}`);
      } else if (src.active_blocking_task_code) {
        parts.push(`aguardando ${src.active_blocking_task_code}`);
      } else {
        parts.push("Na fila");
      }
    } else {
      parts.push("Captando");
    }
  }

  if (elapsed) {
    parts.push(elapsed);
  }
  return parts.join(" · ");
}

export interface ExternalSourcesPanelProps {
  workspaceId: string;
  sources: CarrozExternalSource[];
  onRefresh: () => void;
  onNotice?: (message: string) => void;
}

export const ExternalSourcesPanel: React.FC<ExternalSourcesPanelProps> = ({
  workspaceId,
  sources,
  onRefresh,
  onNotice,
}) => {
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

  // Modal de cadastro em lote / unitário
  const [batchModalOpen, setBatchModalOpen] = useState(false);
  const [urlsText, setUrlsText] = useState("");
  const [agentProfile, setAgentProfile] = useState<CarrozExternalAgentProfile>("agy");
  const [autoSyncDaily, setAutoSyncDaily] = useState(false);
  const [isOwnStock, setIsOwnStock] = useState(false);
  const [submittingBatch, setSubmittingBatch] = useState(false);
  const [batchError, setBatchError] = useState<string | null>(null);

  // Modal de Importação Assistida (HTML/JSON)
  const [assistedTarget, setAssistedTarget] = useState<CarrozExternalSource | null>(null);
  const [assistedContent, setAssistedContent] = useState("");
  const [assistedAgent, setAssistedAgent] = useState<CarrozExternalAgentProfile>("agy");
  const [submittingAssisted, setSubmittingAssisted] = useState(false);
  const [assistedError, setAssistedError] = useState<string | null>(null);

  // Modal de confirmação de exclusão
  const [deleteTarget, setDeleteTarget] = useState<CarrozExternalSource | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [backfillingId, setBackfillingId] = useState<string | null>(null);

  // Modal Configurar / Testar Feed Oficial (XML/JSON)
  const [feedTarget, setFeedTarget] = useState<CarrozExternalSource | null>(null);
  const [feedUrlInput, setFeedUrlInput] = useState("");
  const [feedAutoSync, setFeedAutoSync] = useState(false);
  const [testingFeed, setTestingFeed] = useState(false);
  const [savingFeed, setSavingFeed] = useState(false);
  const [feedError, setFeedError] = useState<string | null>(null);
  const [feedPreview, setFeedPreview] = useState<CarrozExternalFeedTestResponse | null>(null);

  const filtered = sources.filter((src) => {
    if (statusFilter !== "all" && src.sync_status !== statusFilter) return false;
    if (!search.trim()) return true;
    const q = search.trim().toLowerCase();
    return (
      (src.name || "").toLowerCase().includes(q) ||
      src.source_url.toLowerCase().includes(q) ||
      src.platform_hint.toLowerCase().includes(q) ||
      (src.city || "").toLowerCase().includes(q)
    );
  });

  const handleBatchSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBatchError(null);
    const urls = urlsText
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);
    if (urls.length === 0) {
      setBatchError("Informe ao menos uma URL (uma por linha).");
      return;
    }
    setSubmittingBatch(true);
    try {
      const res = await carrozApi.createExternalSourcesBatch(workspaceId, {
        urls,
        agent_profile: agentProfile,
        auto_sync_daily: autoSyncDaily,
        ...(isOwnStock ? { is_own_stock: true } : {}),
        dispatch_now: true,
      });
      setBatchModalOpen(false);
      setUrlsText("");
      setIsOwnStock(false);
      onNotice?.(
        `${res.created.length} vitrine(s) cadastrada(s) e enfileirada(s) no App Agêntico.${
          res.skipped_urls.length > 0 ? ` (${res.skipped_urls.length} duplicada(s) ignorada(s)).` : ""
        }`
      );
      onRefresh();
    } catch (err: any) {
      setBatchError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao cadastrar vitrines externas."
      );
    } finally {
      setSubmittingBatch(false);
    }
  };

  const handleSyncNow = async (source: CarrozExternalSource) => {
    const res = await carrozApi.syncExternalSource(workspaceId, source.id, {
      agent_profile: source.agent_profile,
    });
    if (res.already_active) {
      onNotice?.("Esta vitrine já está em sincronização.");
    } else if (res.sync_engine === "worker_http") {
      onNotice?.("Sincronização rápida iniciada no Worker HTTP.");
    } else {
      onNotice?.(
        `Sincronização enfileirada no App Agêntico${
          res.dev_task_code ? ` (tarefa ${res.dev_task_code})` : ""
        }.`
      );
    }
    onRefresh();
  };

  const handleCancelSync = async (source: CarrozExternalSource) => {
    const res = await carrozApi.cancelExternalSourceSync(workspaceId, source.id);
    onNotice?.(
      res.cancelled_dev_task_code
        ? `Sincronização cancelada e tarefa ${res.cancelled_dev_task_code} destravada.`
        : res.message || "Sincronização cancelada e vitrine destravada."
    );
    onRefresh();
  };

  const handleBackfillPhotos = async (source: CarrozExternalSource) => {
    if (backfillingId) return;
    setBackfillingId(source.id);
    try {
      const res = await carrozApi.backfillExternalSourcePhotos(workspaceId, source.id, 100);
      onNotice?.(
        `Backfill de fotos (${source.name || source.source_url}): ${res.vehicles_updated} veículo(s) atualizado(s), ${res.photos_added} foto(s) importada(s)${
          res.photos_failed > 0 ? `, ${res.photos_failed} falha(s)` : ""
        }.`
      );
      onRefresh();
    } catch (err: any) {
      onNotice?.(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao reimportar fotos faltantes."
      );
    } finally {
      setBackfillingId(null);
    }
  };

  const handleToggleDaily = async (source: CarrozExternalSource, nextValue: boolean) => {
    await carrozApi.updateExternalSource(workspaceId, source.id, {
      auto_sync_daily: nextValue,
    });
    onRefresh();
  };

  const handleToggleOwnStock = async (source: CarrozExternalSource, nextValue: boolean) => {
    await carrozApi.updateExternalSource(workspaceId, source.id, {
      is_own_stock: nextValue,
    });
    onNotice?.(
      nextValue
        ? `Vitrine "${source.name || source.source_url}" marcada como Estoque Próprio.`
        : `Vitrine "${source.name || source.source_url}" definida como Vitrine Parceira.`
    );
    onRefresh();
  };

  const handleAssistedSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assistedTarget) return;
    if (assistedContent.trim().length < 20) {
      setAssistedError("Cole o conteúdo HTML, texto ou JSON completo da página (mínimo 20 caracteres).");
      return;
    }
    setAssistedError(null);
    setSubmittingAssisted(true);
    try {
      const res = await carrozApi.assistedImportExternalSource(workspaceId, assistedTarget.id, {
        raw_content: assistedContent,
        agent_profile: assistedAgent,
      });
      if (res.dispatch_status === "mass_drop_blocked") {
        setAssistedError(
          res.message ||
            "Baixa em massa bloqueada por segurança. Cole o <html> completo do estoque no F12 e tente novamente."
        );
        onRefresh();
        return;
      }
      setAssistedTarget(null);
      setAssistedContent("");
      if (res.dispatch_status === "completed_deterministic") {
        onNotice?.(
          res.message ||
            `Importação concluída: ${res.vehicles_processed ?? 0} veículo(s) processado(s).`
        );
      } else {
        onNotice?.(
          `Importação assistida enviada ao Agêntico${
            res.dev_task_code ? ` (tarefa ${res.dev_task_code})` : ""
          }.`
        );
      }
      onRefresh();
    } catch (err: any) {
      setAssistedError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao enviar importação assistida."
      );
    } finally {
      setSubmittingAssisted(false);
    }
  };

  const openFeedModal = (src: CarrozExternalSource) => {
    setFeedTarget(src);
    setFeedUrlInput(src.feed_url || "");
    setFeedAutoSync(Boolean(src.auto_sync_daily));
    setFeedError(null);
    setFeedPreview(null);
  };

  const handleTestFeed = async () => {
    if (!feedTarget) return;
    const trimmed = feedUrlInput.trim();
    if (!trimmed) {
      setFeedError("Informe a URL pública do feed XML ou JSON antes de testar.");
      return;
    }
    setFeedError(null);
    setFeedPreview(null);
    setTestingFeed(true);
    try {
      const res = await carrozApi.testExternalSourceFeed(workspaceId, feedTarget.id, {
        feed_url: trimmed,
      });
      setFeedPreview(res);
    } catch (err: any) {
      setFeedError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Falha ao ler ou interpretar o feed informado."
      );
    } finally {
      setTestingFeed(false);
    }
  };

  const handleSaveFeed = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!feedTarget) return;
    const trimmed = feedUrlInput.trim();
    setFeedError(null);
    setSavingFeed(true);
    try {
      await carrozApi.updateExternalSource(workspaceId, feedTarget.id, {
        feed_url: trimmed || null,
        auto_sync_daily: feedAutoSync,
      });
      const targetName = feedTarget.name || feedTarget.source_url;
      setFeedTarget(null);
      setFeedPreview(null);
      onNotice?.(
        trimmed
          ? `Feed oficial salvo para "${targetName}".`
          : `Feed oficial removido de "${targetName}".`
      );
      onRefresh();
    } catch (err: any) {
      setFeedError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao salvar configuração de feed."
      );
    } finally {
      setSavingFeed(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await carrozApi.deleteExternalSource(workspaceId, deleteTarget.id);
      setDeleteTarget(null);
      onNotice?.("Vitrine externa removida.");
      onRefresh();
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-4">
      <ListingFilters
        tabs={[
          { id: "all", label: "Todas", count: sources.length },
          {
            id: "synced",
            label: "Sincronizadas",
            count: sources.filter((s) => s.sync_status === "synced").length,
          },
          {
            id: "queued",
            label: "Na fila",
            count: sources.filter((s) => s.sync_status === "queued" || s.sync_status === "running").length,
          },
          {
            id: "blocked_waf",
            label: "Bloqueadas WAF",
            count: sources.filter((s) => s.sync_status === "blocked_waf").length,
          },
        ]}
        activeTab={statusFilter}
        onTabChange={setStatusFilter}
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar garagem, URL ou cidade..."
        tableKey="carroz-external-sources"
        rightSlot={
          <Button
            size="sm"
            className="h-8 gap-1.5 text-xs"
            onClick={() => {
              setBatchError(null);
              setBatchModalOpen(true);
            }}
          >
            <IconPlus size={14} />
            <span>Adicionar URLs</span>
          </Button>
        }
      />

      <DataTableCard tableKey="carroz-external-sources">
        {filtered.length === 0 ? (
          <EmptyState
            icon={<IconWorldDownload size={24} />}
            title="Nenhuma vitrine externa cadastrada"
            description="Cadastre uma ou várias URLs de garagens públicas para captar o estoque via App Agêntico."
            actionLabel="Adicionar URLs"
            onAction={() => setBatchModalOpen(true)}
          />
        ) : (
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-border text-left text-muted-foreground">
                <th className="py-2 px-3 font-medium">Garagem de Origem</th>
                <th className="py-2 px-3 font-medium">Contato Privado</th>
                <th className="py-2 px-3 font-medium text-right">Veículos</th>
                <th className="py-2 px-3 font-medium">Status</th>
                <th className="py-2 px-3 font-medium">Estoque Próprio</th>
                <th className="py-2 px-3 font-medium">Sync Diário</th>
                <th className="py-2 px-3 font-medium">Agêntico</th>
                <th className="py-2 px-3 w-12" />
              </tr>
            </thead>
            <tbody>
              {filtered.map((src) => {
                const statusInfo = SYNC_STATUS_MAP[src.sync_status] || SYNC_STATUS_MAP.pending;
                const displayPhone = src.whatsapp || src.phone;
                const cleanWa = (src.whatsapp || src.phone || "").replace(/\D/g, "");
                return (
                  <tr key={src.id} className="border-b border-border/60 last:border-0">
                    <td className="py-2.5 px-3">
                      <div className="flex flex-wrap items-center gap-1.5 font-medium text-foreground">
                        <span>{src.name || "Aguardando captação"}</span>
                        {src.is_own_stock && <StatusBadge variant="info">Estoque Próprio</StatusBadge>}
                        {src.feed_url && <StatusBadge variant="success">Feed Oficial</StatusBadge>}
                      </div>
                      <div className="flex items-center gap-2 text-[11px] text-muted-foreground mt-0.5">
                        <a
                          href={src.source_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 hover:text-foreground truncate max-w-[260px]"
                        >
                          <span className="truncate">{src.source_url}</span>
                          <IconExternalLink size={12} />
                        </a>
                        <span>· {src.platform_hint}</span>
                      </div>
                      {src.sync_error && (
                        <p className="text-[11px] text-amber-600 mt-1 max-w-md">{src.sync_error}</p>
                      )}
                    </td>
                    <td className="py-2.5 px-3">
                      {displayPhone ? (
                        <div className="flex items-center gap-2">
                          <span className="tabular-nums">{displayPhone}</span>
                          {cleanWa && (
                            <a
                              href={`https://wa.me/${cleanWa}`}
                              target="_blank"
                              rel="noopener noreferrer"
                              title="Chamar garagem no WhatsApp"
                              className="text-emerald-600 hover:text-emerald-700"
                            >
                              <IconBrandWhatsapp size={15} />
                            </a>
                          )}
                        </div>
                      ) : (
                        <span className="text-muted-foreground">-</span>
                      )}
                      {(src.city || src.state) && (
                        <div className="text-[11px] text-muted-foreground">
                          {[src.city, src.state].filter(Boolean).join(" - ")}
                        </div>
                      )}
                    </td>
                    <td className="py-2.5 px-3 text-right font-semibold tabular-nums">
                      {src.vehicles_count}
                    </td>
                    <td className="py-2.5 px-3">
                      <StatusBadge variant={statusInfo.variant} dot>
                        {statusInfo.label}
                      </StatusBadge>
                      {(() => {
                        const telemetry = formatSyncTelemetryLine(src);
                        return telemetry ? (
                          <p className="text-[11px] text-muted-foreground mt-1">{telemetry}</p>
                        ) : null;
                      })()}
                    </td>
                    <td className="py-2.5 px-3">
                      <Switch
                        checked={Boolean(src.is_own_stock)}
                        aria-label={`Estoque Próprio ${src.name || src.source_url}`}
                        onCheckedChange={(checked) => void handleToggleOwnStock(src, checked)}
                      />
                    </td>
                    <td className="py-2.5 px-3">
                      <Switch
                        checked={src.auto_sync_daily}
                        onCheckedChange={(checked) => void handleToggleDaily(src, checked)}
                      />
                    </td>
                    <td className="py-2.5 px-3">
                      <div className="flex flex-col gap-0.5">
                        <span className="text-[11px] text-muted-foreground">
                          {src.sync_engine === "worker_http"
                            ? "Motor: Worker HTTP"
                            : `Agente: ${src.agent_profile}`}
                        </span>
                        {src.last_dev_task_code && (
                          <a
                            href={`/ia/${src.agent_profile || "agy"}`}
                            className="inline-flex items-center gap-1 text-[11px] text-primary hover:underline"
                          >
                            <IconRobot size={12} />
                            <span>{src.last_dev_task_code}</span>
                          </a>
                        )}
                      </div>
                    </td>
                    <td className="py-2.5 px-3 text-right">
                      <ActionMenu>
                        <ActionMenuItem
                          icon={<IconRefresh size={14} />}
                          disabled={src.sync_status === "queued" || src.sync_status === "running"}
                          onClick={() => void handleSyncNow(src)}
                        >
                          {src.sync_status === "queued" || src.sync_status === "running"
                            ? "Sincronização em curso..."
                            : "Sincronizar agora"}
                        </ActionMenuItem>
                        {(src.sync_status === "queued" || src.sync_status === "running") && (
                          <ActionMenuItem
                            icon={<IconPlayerStop size={14} />}
                            variant="danger"
                            onClick={() => void handleCancelSync(src)}
                          >
                            Cancelar / Destravar
                          </ActionMenuItem>
                        )}
                        <ActionMenuItem
                          icon={<IconPhoto size={14} />}
                          disabled={backfillingId === src.id}
                          onClick={() => void handleBackfillPhotos(src)}
                        >
                          {backfillingId === src.id
                            ? "Reimportando fotos..."
                            : "Reimportar fotos faltantes"}
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconRss size={14} />}
                          onClick={() => openFeedModal(src)}
                        >
                          Configurar Feed (XML/JSON)
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconClipboardText size={14} />}
                          onClick={() => {
                            setAssistedTarget(src);
                            setAssistedContent("");
                            setAssistedAgent(src.agent_profile || "agy");
                            setAssistedError(null);
                          }}
                        >
                          Importação Assistida (HTML/JSON)
                        </ActionMenuItem>
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => setDeleteTarget(src)}
                        >
                          Excluir
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </DataTableCard>

      {/* Modal Cadastro em Lote / Unitário */}
      <Modal
        open={batchModalOpen}
        onClose={() => setBatchModalOpen(false)}
        size="lg"
        icon={<IconWorldDownload size={18} />}
        title="Adicionar Vitrines Externas"
        subtitle="Informe 1 ou mais URLs públicas de estoque (uma por linha). Plataformas conhecidas sincronizam via Worker HTTP; demais sites usam o App Agêntico."
        footer={
          <div className="flex justify-end gap-2 w-full">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setBatchModalOpen(false)}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="carroz-batch-sources-form"
              size="sm"
              disabled={submittingBatch}
            >
              {submittingBatch ? "Enfileirando..." : "Cadastrar e Captar"}
            </Button>
          </div>
        }
      >
        <form id="carroz-batch-sources-form" onSubmit={handleBatchSubmit} className="space-y-4">
          {batchError && (
            <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {batchError}
            </div>
          )}

          <div>
            <label className="block text-xs font-medium mb-1">URLs dos estoques externos</label>
            <textarea
              required
              rows={6}
              value={urlsText}
              onChange={(e) => setUrlsText(e.target.value)}
              placeholder={
                "https://imperatrizveiculoss.com.br/estoque/\nhttps://pcarveiculos.com.br/Veiculos"
              }
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs font-mono"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-end">
            <div>
              <label className="block text-xs font-medium mb-1">Agente executor</label>
              <SearchableSelect
                options={AGENT_OPTIONS}
                value={agentProfile}
                onChange={(val) => setAgentProfile(val as CarrozExternalAgentProfile)}
              />
            </div>

            <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
              <div>
                <p className="text-xs font-medium">Sincronização diária automática</p>
                <p className="text-[11px] text-muted-foreground">
                  Opcional: atualiza o estoque uma vez por dia.
                </p>
              </div>
              <Switch checked={autoSyncDaily} onCheckedChange={setAutoSyncDaily} />
            </div>
          </div>

          <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
            <div>
              <p className="text-xs font-medium">Marcar como Estoque Próprio</p>
              <p className="text-[11px] text-muted-foreground">
                Veículos desta vitrine alimentam o Estoque Próprio da revenda (sem tratar como parceiro).
              </p>
            </div>
            <Switch
              checked={isOwnStock}
              aria-label="Marcar como Estoque Próprio"
              onCheckedChange={setIsOwnStock}
            />
          </div>
        </form>
      </Modal>

      {/* Modal Importação Assistida */}
      <Modal
        open={Boolean(assistedTarget)}
        onClose={() => setAssistedTarget(null)}
        size="lg"
        icon={<IconClipboardText size={18} />}
        title="Importação Assistida (HTML do F12 / JSON / XML)"
        subtitle={
          assistedTarget
            ? `Cole o HTML completo copiado do navegador para ${assistedTarget.name || assistedTarget.source_url}`
            : undefined
        }
        footer={
          <div className="flex justify-end gap-2 w-full">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => setAssistedTarget(null)}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="carroz-assisted-import-form"
              size="sm"
              disabled={submittingAssisted}
            >
              {submittingAssisted ? "Importando..." : "Importar"}
            </Button>
          </div>
        }
      >
        <form id="carroz-assisted-import-form" onSubmit={handleAssistedSubmit} className="space-y-4">
          {assistedError && (
            <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {assistedError}
            </div>
          )}

          <div className="rounded-md border border-border bg-muted/30 p-3 space-y-1.5 text-xs text-muted-foreground">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-medium text-foreground">Como copiar o HTML completo pelo F12:</p>
              {assistedTarget?.source_url && (
                <a
                  href={assistedTarget.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-primary hover:underline font-medium"
                >
                  <span>Abrir vitrine</span>
                  <IconExternalLink size={12} />
                </a>
              )}
            </div>
            <ol className="list-decimal list-inside space-y-0.5 text-[11px]">
              <li>Abra o site da vitrine no navegador normalmente.</li>
              <li>
                Pressione <kbd className="rounded border px-1 py-0.5 font-mono text-[10px]">F12</kbd> →
                aba <strong>Elements</strong> → clique direito em{" "}
                <code className="font-mono">&lt;html&gt;</code> →{" "}
                <strong>Copy → Copy outerHTML</strong> (ou use <code className="font-mono">Ctrl + U</code> e{" "}
                <code className="font-mono">Ctrl + A</code>).
              </li>
              <li>Cole tudo abaixo e clique em <strong>Importar</strong> (sem limite de 120 KB).</li>
            </ol>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label htmlFor="carroz-assisted-content-input" className="block text-xs font-medium">
                Conteúdo HTML (F12) / JSON / XML
              </label>
              {assistedContent.trim().length > 0 && (
                <span className="text-[11px] font-mono tabular-nums text-muted-foreground">
                  {Math.max(1, Math.round(assistedContent.length / 1024))} KB colado(s)
                </span>
              )}
            </div>
            <textarea
              id="carroz-assisted-content-input"
              required
              rows={8}
              value={assistedContent}
              onChange={(e) => setAssistedContent(e.target.value)}
              placeholder="Cole aqui o outerHTML completo copiado no F12 (ou JSON/XML)..."
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs font-mono"
            />
          </div>

          <div>
            <label className="block text-xs font-medium mb-1">
              Agente de fallback (usado apenas se o HTML/JSON não for reconhecido)
            </label>
            <SearchableSelect
              options={AGENT_OPTIONS}
              value={assistedAgent}
              onChange={(val) => setAssistedAgent(val as CarrozExternalAgentProfile)}
            />
          </div>
        </form>
      </Modal>

      {/* Modal Configurar / Testar Feed Oficial */}
      <Modal
        open={Boolean(feedTarget)}
        onClose={() => {
          setFeedTarget(null);
          setFeedPreview(null);
        }}
        size="lg"
        icon={<IconRss size={18} />}
        title="Configurar Feed Oficial (XML / JSON)"
        subtitle={
          feedTarget
            ? `Quando preenchido, a sincronização de ${feedTarget.name || feedTarget.source_url} lê o feed diretamente (ideal para sites com WAF).`
            : undefined
        }
        footer={
          <div className="flex justify-end gap-2 w-full">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                setFeedTarget(null);
                setFeedPreview(null);
              }}
            >
              Cancelar
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={testingFeed || savingFeed}
              onClick={() => void handleTestFeed()}
            >
              {testingFeed ? "Testando..." : "Testar Feed"}
            </Button>
            <Button
              type="submit"
              form="carroz-feed-config-form"
              size="sm"
              disabled={savingFeed || testingFeed}
            >
              {savingFeed ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <form id="carroz-feed-config-form" onSubmit={handleSaveFeed} className="space-y-4">
          {feedError && (
            <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {feedError}
            </div>
          )}

          <div>
            <label htmlFor="carroz-feed-url-input" className="block text-xs font-medium mb-1">
              URL do Feed Oficial (XML ou JSON)
            </label>
            <input
              id="carroz-feed-url-input"
              type="url"
              value={feedUrlInput}
              onChange={(e) => {
                setFeedUrlInput(e.target.value);
                setFeedPreview(null);
              }}
              placeholder="https://integracao.exemplo.com.br/estoque.xml"
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs font-mono"
            />
            <p className="text-[11px] text-muted-foreground mt-1">
              Compatível com feeds XML/JSON automotivos padrão (Carro57/Múltipla, Webmotors, iCarros, OLX e Meta). Deixe vazio e salve para remover o feed.
            </p>
          </div>

          <div className="flex items-center justify-between rounded-md border border-border px-3 py-2">
            <div>
              <p className="text-xs font-medium">Ativar sincronização diária automática</p>
              <p className="text-[11px] text-muted-foreground">
                Atualiza o estoque automaticamente uma vez por dia pelo Worker HTTP.
              </p>
            </div>
            <Switch
              checked={feedAutoSync}
              aria-label="Ativar sincronização diária automática do feed"
              onCheckedChange={setFeedAutoSync}
            />
          </div>

          {feedPreview && (
            <div className="rounded-md border border-border bg-muted/30 p-3 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-semibold text-foreground">
                  Prévia lida com sucesso ({feedPreview.detected_format === "json_feed" ? "JSON" : "XML"})
                </p>
                <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono tabular-nums">
                  <StatusBadge variant="success">
                    {feedPreview.vehicles_found} veículo(s)
                  </StatusBadge>
                  <StatusBadge variant="info">
                    {feedPreview.vehicles_with_photos} com foto · {feedPreview.total_photos} foto(s)
                  </StatusBadge>
                </div>
              </div>

              {feedPreview.warning && (
                <p className="text-[11px] text-amber-600">{feedPreview.warning}</p>
              )}

              {feedPreview.sample.length > 0 && (
                <div className="divide-y divide-border/60 rounded border border-border/60 bg-background">
                  {feedPreview.sample.map((item) => (
                    <div
                      key={item.external_id}
                      className="flex flex-wrap items-center justify-between gap-2 px-2.5 py-1.5 text-[11px]"
                    >
                      <span className="font-medium text-foreground">
                        {item.brand} {item.model}
                        {item.version ? ` ${item.version}` : ""}
                        {item.model_year ? ` (${item.model_year})` : ""}
                      </span>
                      <span className="font-mono tabular-nums text-muted-foreground">
                        #{item.external_id} ·{" "}
                        {item.asking_price_cents > 0 ? formatCurrencyBRL(item.asking_price_cents) : "Sob consulta"} ·{" "}
                        {item.photos_count} foto(s)
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </form>
      </Modal>

      {/* Modal Confirmação de Exclusão */}
      <Modal
        open={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        title="Excluir Vitrine Externa"
        footer={
          <div className="flex justify-end gap-2 w-full">
            <Button type="button" variant="outline" size="sm" onClick={() => setDeleteTarget(null)}>
              Cancelar
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              disabled={deleting}
              onClick={() => void handleConfirmDelete()}
            >
              {deleting ? "Excluindo..." : "Excluir"}
            </Button>
          </div>
        }
      >
        <p className="text-xs text-muted-foreground">
          Deseja remover a vitrine{" "}
          <strong className="text-foreground">
            {deleteTarget?.name || deleteTarget?.source_url}
          </strong>
          ? Os veículos já importados permanecem no estoque sem vínculo com a vitrine removida.
        </p>
      </Modal>
    </div>
  );
};
