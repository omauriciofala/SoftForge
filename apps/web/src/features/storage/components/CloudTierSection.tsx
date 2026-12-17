import React, { useCallback, useEffect, useState } from "react";
import {
  IconCloud,
  IconCloudCheck,
  IconCloudUpload,
  IconDatabase,
  IconFolderCheck,
  IconLock,
  IconRefresh,
  IconServer,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import {
  formatFileSize,
  type StorageCloudActionSummary,
  type StorageCloudStatusResponse,
} from "../types";

export interface CloudTierSectionProps {
  workspaceId: string;
  onStatusBanner?: (type: "ok" | "err", message: string) => void;
  onRefreshExplorer?: () => void;
}

export const CloudTierSection: React.FC<CloudTierSectionProps> = ({
  workspaceId,
  onStatusBanner,
  onRefreshExplorer,
}) => {
  const [statusData, setStatusData] = useState<StorageCloudStatusResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [savingPolicy, setSavingPolicy] = useState<boolean>(false);
  const [runningAction, setRunningAction] = useState<string | null>(null);
  const [lastActionResult, setLastActionResult] = useState<StorageCloudActionSummary | null>(null);

  const [enabled, setEnabled] = useState<boolean>(true);
  const [retentionDays, setRetentionDays] = useState<string>("60");
  const [remoteBase, setRemoteBase] = useState<string>("");
  const [autoSyncEnabled, setAutoSyncEnabled] = useState<boolean>(true);
  const [autoOffloadEnabled, setAutoOffloadEnabled] = useState<boolean>(true);

  const fetchCloudStatus = useCallback(async () => {
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<StorageCloudStatusResponse>(
        `/api/v1/workspaces/${workspaceId}/storage/cloud/status`
      );
      setStatusData(res.data);
      setEnabled(Boolean(res.data.policy.enabled));
      setRetentionDays(String(res.data.policy.retention_days || 60));
      setRemoteBase(res.data.policy.remote_base || "");
      setAutoSyncEnabled(Boolean(res.data.policy.auto_sync_enabled));
      setAutoOffloadEnabled(Boolean(res.data.policy.auto_offload_enabled));
    } catch (err: any) {
      const msg =
        err?.response?.data?.message ||
        err?.response?.data?.detail ||
        "Falha ao carregar status da integração Google Drive.";
      onStatusBanner?.("err", String(msg));
    } finally {
      setLoading(false);
    }
  }, [workspaceId, onStatusBanner]);

  useEffect(() => {
    void fetchCloudStatus();
  }, [fetchCloudStatus]);

  const handleSavePolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingPolicy(true);
    try {
      const parsedDays = Math.max(1, Math.min(3650, Number(retentionDays) || 60));
      await AXIOS_INSTANCE.put(`/api/v1/workspaces/${workspaceId}/storage/cloud/policy`, {
        enabled,
        retention_days: parsedDays,
        remote_base: remoteBase.trim() || null,
        auto_sync_enabled: autoSyncEnabled,
        auto_offload_enabled: autoOffloadEnabled,
      });
      onStatusBanner?.("ok", "Política de retenção e nuvem atualizada com sucesso.");
      await fetchCloudStatus();
      onRefreshExplorer?.();
    } catch (err: any) {
      const msg =
        err?.response?.data?.message ||
        err?.response?.data?.detail ||
        "Falha ao salvar política (requer perfil Admin ou Owner).";
      onStatusBanner?.("err", String(msg));
    } finally {
      setSavingPolicy(false);
    }
  };

  const runCloudAction = async (
    actionKey: "sync" | "offload_dry" | "offload_real" | "migrate"
  ) => {
    setRunningAction(actionKey);
    try {
      let endpoint = `/api/v1/workspaces/${workspaceId}/storage/cloud/sync`;
      let params: Record<string, string> | undefined;
      if (actionKey === "offload_dry") {
        endpoint = `/api/v1/workspaces/${workspaceId}/storage/cloud/offload`;
        params = { dry_run: "true" };
      } else if (actionKey === "offload_real") {
        endpoint = `/api/v1/workspaces/${workspaceId}/storage/cloud/offload`;
      } else if (actionKey === "migrate") {
        endpoint = `/api/v1/workspaces/${workspaceId}/storage/cloud/migrate-layout`;
      }
      const res = await AXIOS_INSTANCE.post<StorageCloudActionSummary>(
        endpoint,
        undefined,
        params ? { params } : undefined
      );
      setLastActionResult(res.data);
      onStatusBanner?.("ok", res.data.message || "Operação concluída.");
      await fetchCloudStatus();
      onRefreshExplorer?.();
    } catch (err: any) {
      const msg =
        err?.response?.data?.message ||
        err?.response?.data?.detail ||
        "Falha ao executar ação na nuvem.";
      onStatusBanner?.("err", String(msg));
    } finally {
      setRunningAction(null);
    }
  };

  const totalFilesCount =
    (statusData?.local_only_count || 0) +
    (statusData?.synced_count || 0) +
    (statusData?.cloud_only_count || 0);

  return (
    <div className="space-y-4">
      {/* Status do Driver rclone / Google Drive */}
      <Card className="border-border/80">
        <CardContent className="p-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div
              className={`h-10 w-10 rounded-lg flex items-center justify-center shrink-0 ${
                statusData?.driver_online
                  ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                  : "bg-amber-500/15 text-amber-600 dark:text-amber-400"
              }`}
            >
              <IconCloud size={22} />
            </div>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold text-foreground">
                  Google Drive (`rclone rcd`)
                </span>
                <span
                  className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${
                    statusData?.driver_online
                      ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                      : "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                  }`}
                >
                  {loading
                    ? "Verificando..."
                    : statusData?.driver_online
                      ? "Conectado"
                      : "Indisponível"}
                </span>
              </div>
              <div className="text-xs text-muted-foreground truncate">
                {statusData?.driver_message || "Consultando ponte rclone no host..."}
              </div>
              {statusData?.policy.effective_remote_base && (
                <div className="text-[11px] font-mono text-muted-foreground mt-0.5 truncate">
                  Destino remoto: {statusData.policy.effective_remote_base}
                </div>
              )}
            </div>
          </div>

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => void fetchCloudStatus()}
            disabled={loading}
            className="gap-1.5"
          >
            <IconRefresh size={14} className={loading ? "animate-spin" : ""} />
            Atualizar Status
          </Button>
        </CardContent>
      </Card>

      {/* KPIs de Distribuição Local vs. Nuvem */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <Card>
          <CardContent className="p-3.5 flex items-center justify-between">
            <div className="space-y-0.5">
              <div className="text-xs font-medium text-muted-foreground">Apenas Local (SSD)</div>
              <div className="text-base font-bold text-foreground">
                {formatFileSize(statusData?.local_only_bytes || 0)}
              </div>
              <div className="text-[11px] text-muted-foreground">
                {statusData?.local_only_count ?? 0} arquivo(s) pendente(s) de envio
              </div>
            </div>
            <div className="h-9 w-9 rounded-lg bg-slate-500/12 text-slate-600 dark:text-slate-300 flex items-center justify-center">
              <IconServer size={19} />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-3.5 flex items-center justify-between">
            <div className="space-y-0.5">
              <div className="text-xs font-medium text-muted-foreground">
                Sincronizado (Local + Drive)
              </div>
              <div className="text-base font-bold text-foreground">
                {formatFileSize(statusData?.synced_bytes || 0)}
              </div>
              <div className="text-[11px] text-muted-foreground">
                {statusData?.synced_count ?? 0} arq · {statusData?.eligible_offload_count ?? 0}{" "}
                elegível(is) &gt; {statusData?.policy.retention_days || 60}d
              </div>
            </div>
            <div className="h-9 w-9 rounded-lg bg-sky-500/12 text-sky-600 dark:text-sky-400 flex items-center justify-center">
              <IconCloudCheck size={19} />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-3.5 flex items-center justify-between">
            <div className="space-y-0.5">
              <div className="text-xs font-medium text-muted-foreground">
                Somente na Nuvem (SSD livre)
              </div>
              <div className="text-base font-bold text-emerald-600 dark:text-emerald-400">
                {formatFileSize(statusData?.saved_local_bytes || 0)}
              </div>
              <div className="text-[11px] text-muted-foreground">
                {statusData?.cloud_only_count ?? 0} arquivo(s) · miniaturas locais ativas
              </div>
            </div>
            <div className="h-9 w-9 rounded-lg bg-emerald-500/12 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
              <IconCloud size={19} />
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-3.5 flex items-center justify-between">
            <div className="space-y-0.5">
              <div className="text-xs font-medium text-muted-foreground">
                Fixados & Layout Antigo
              </div>
              <div className="text-base font-bold text-foreground">
                {statusData?.pinned_count ?? 0} fixado(s)
              </div>
              <div className="text-[11px] text-muted-foreground">
                {statusData?.legacy_layout_count ?? 0} caminho(s) fora de AAAA/MM ({totalFilesCount}{" "}
                total)
              </div>
            </div>
            <div className="h-9 w-9 rounded-lg bg-violet-500/12 text-violet-600 dark:text-violet-400 flex items-center justify-center">
              <IconLock size={19} />
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Ações Operacionais + Política de Retenção */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <Card className="border-border/80">
          <CardContent className="p-4 space-y-3">
            <div>
              <h3 className="text-sm font-semibold text-foreground">
                Operações de Sincronização & Offload
              </h3>
              <p className="text-xs text-muted-foreground">
                Cópias no Google Drive são 100% aditivas (nunca apagamos arquivos da nuvem). Ao abrir
                um item em modo Somente na Nuvem, ele é restaurado automaticamente para o disco.
              </p>
            </div>

            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                size="sm"
                onClick={() => void runCloudAction("sync")}
                disabled={runningAction !== null}
                className="gap-1.5"
              >
                <IconCloudUpload size={15} />
                {runningAction === "sync"
                  ? "Sincronizando..."
                  : `Sincronizar pendentes (${statusData?.local_only_count ?? 0})`}
              </Button>

              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void runCloudAction("offload_dry")}
                disabled={runningAction !== null}
                className="gap-1.5"
              >
                <IconDatabase size={15} />
                {runningAction === "offload_dry"
                  ? "Simulando..."
                  : `Simular offload (> ${statusData?.policy.retention_days || 60}d)`}
              </Button>

              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void runCloudAction("offload_real")}
                disabled={runningAction !== null}
                className="gap-1.5"
              >
                <IconCloud size={15} />
                {runningAction === "offload_real" ? "Executando..." : "Executar offload agora"}
              </Button>

              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void runCloudAction("migrate")}
                disabled={runningAction !== null}
                className="gap-1.5"
              >
                <IconFolderCheck size={15} />
                {runningAction === "migrate"
                  ? "Migrando..."
                  : `Migrar caminhos antigos (${statusData?.legacy_layout_count ?? 0})`}
              </Button>
            </div>

            {lastActionResult && (
              <div className="rounded-md border border-border bg-muted/35 p-3 text-xs space-y-1">
                <div className="font-semibold text-foreground">{lastActionResult.message}</div>
                <div className="text-muted-foreground">
                  Processados: {lastActionResult.processed} · Sucesso: {lastActionResult.succeeded} ·
                  Ignorados: {lastActionResult.skipped} · Erros: {lastActionResult.failed}
                  {lastActionResult.bytes_freed > 0
                    ? ` · Liberado: ${formatFileSize(lastActionResult.bytes_freed)}`
                    : ""}
                </div>
                {Array.isArray(lastActionResult.errors) && lastActionResult.errors.length > 0 && (
                  <ul className="list-disc pl-4 text-destructive text-[11px] space-y-0.5 pt-1">
                    {lastActionResult.errors.map((errMsg, idx) => (
                      <li key={idx}>{errMsg}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="border-border/80">
          <CardContent className="p-4">
            <form onSubmit={(e) => void handleSavePolicy(e)} className="space-y-3">
              <div>
                <h3 className="text-sm font-semibold text-foreground">
                  Política de Retenção do Workspace
                </h3>
                <p className="text-xs text-muted-foreground">
                  Arquivos sem acesso há mais de N dias (exceto fixados localmente) permanecem
                  apenas no Google Drive mantendo suas miniaturas locais.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label className="text-xs font-medium text-muted-foreground">
                    Dias de retenção local (inatividade)
                  </label>
                  <Input
                    type="number"
                    min={1}
                    max={3650}
                    value={retentionDays}
                    onChange={(e) => setRetentionDays(e.target.value)}
                    className="h-8 text-xs"
                  />
                </div>
                <div className="space-y-1">
                  <label className="text-xs font-medium text-muted-foreground">
                    Pasta remota no Google Drive (opcional)
                  </label>
                  <Input
                    value={remoteBase}
                    onChange={(e) => setRemoteBase(e.target.value)}
                    placeholder={statusData?.policy.effective_remote_base || "gdrive_agentico:..."}
                    className="h-8 text-xs font-mono"
                  />
                </div>
              </div>

              <div className="space-y-2 pt-1">
                <Switch
                  size="sm"
                  checked={enabled}
                  onCheckedChange={setEnabled}
                  label="Ativar integração com Google Drive neste workspace"
                />
                <Switch
                  size="sm"
                  checked={autoSyncEnabled}
                  onCheckedChange={setAutoSyncEnabled}
                  label="Sincronizar novos arquivos automaticamente em segundo plano"
                />
                <Switch
                  size="sm"
                  checked={autoOffloadEnabled}
                  onCheckedChange={setAutoOffloadEnabled}
                  label="Liberar cópia local automaticamente após período de inatividade"
                />
              </div>

              <div className="flex justify-end pt-1">
                <Button type="submit" size="sm" disabled={savingPolicy}>
                  {savingPolicy ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
};
