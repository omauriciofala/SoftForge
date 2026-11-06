import { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconDeviceMobile,
  IconPackage,
  IconRefresh,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { Button } from "@/components/ui/button";
import { DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { Switch } from "@/components/ui/switch";
import {
  SuprimentosBootstrapResponse,
  SuprimentosMaterial,
  fetchSuprimentosBootstrap,
  formatQty,
} from "../suprimentos_saldos/suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_aplicacoes",
  appId: "suprimentos",
  slug: "aplicacoes",
  aliases: ["stock_app_control", "aplicacoes-app"],
  label: "Aplicações no App",
  icon: IconDeviceMobile,
  category: "addon" as const,
  order: 120,
  showInSidebar: false,
};

export function SuprimentosAplicacoesView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [onlyAppEnabled, setOnlyAppEnabled] = useState(false);

  const loadData = useCallback(async () => {
    if (!activeWorkspace?.id) return;
    setLoading(true);
    try {
      const res = await fetchSuprimentosBootstrap(activeWorkspace.id);
      setData(res);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace?.id]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const materials = data?.materials || [];

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return materials.filter((m) => {
      if (onlyAppEnabled && !m.app_control_enabled) return false;
      if (!q) return true;
      return (
        m.code.toLowerCase().includes(q) ||
        m.name.toLowerCase().includes(q) ||
        (m.department_name || "").toLowerCase().includes(q)
      );
    });
  }, [materials, search, onlyAppEnabled]);

  const handleToggleAppControl = async (m: SuprimentosMaterial, enabled: boolean) => {
    if (!activeWorkspace?.id) return;
    await AXIOS_INSTANCE.put(
      `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/materials/${m.id}`,
      {
        code: m.code,
        code_own: m.code_own,
        name: m.name,
        short_name: m.short_name,
        legacy_name: m.legacy_name,
        unit_id: m.unit_id,
        department_id: m.department_id,
        has_serial_number: m.has_serial_number,
        has_batch_number: m.has_batch_number,
        app_control_enabled: enabled,
        is_blocked: m.is_blocked,
        min_stock: m.min_stock,
        unit_cost: m.unit_cost,
        requester_codes: m.requester_codes,
        notes: m.notes,
      }
    );
    await loadData();
  };

  const appEnabledCount = materials.filter((m) => m.app_control_enabled).length;
  const totalAppliedRam = materials.reduce((acc, m) => acc + (m.applied_ram_qty || 0), 0);

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Aplicações no App"
        subtitle="Materiais liberados no app técnico e conciliação de campo."
        count={filtered.length}
        countLabel="materiais"
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={loadData}
              disabled={loading}
            >
              <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
              <span>Atualizar</span>
            </Button>
          </div>
        }
      />

      <KpiGrid cols={3}>
        <KpiCard
          label="Materiais no Catálogo"
          value={materials.length}
          icon={<IconPackage size={18} />}
          variant="default"
        />
        <KpiCard
          label="Habilitados no App Técnico"
          value={appEnabledCount}
          icon={<IconDeviceMobile size={18} />}
          variant="success"
        />
        <KpiCard
          label="Aplicados em Campo (RAM)"
          value={formatQty(totalAppliedRam)}
          icon={<IconCheck size={18} />}
          variant="info"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar material por código, nome ou departamento..."
        onReset={() => {
          setSearch("");
          setOnlyAppEnabled(false);
        }}
      >
        <div className="flex items-center gap-2 rounded-lg border border-border px-3 py-1.5 text-xs">
          <span className="font-medium text-muted-foreground">Apenas habilitados no App</span>
          <Switch checked={onlyAppEnabled} onCheckedChange={setOnlyAppEnabled} />
        </div>
      </ListingFilters>

      <DataTableCard>
        {filtered.length === 0 ? (
          <EmptyState
            icon={<IconDeviceMobile size={28} />}
            title="Nenhum material configurado para o App"
            description="Cadastre materiais no catálogo e ative o controle mobile para baixas em campo."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-28">Código</th>
                  <th className="py-2.5 px-3">Material</th>
                  <th className="py-2.5 px-3 w-44">Departamento</th>
                  <th className="py-2.5 px-3 w-20 text-center">Unid.</th>
                  <th className="py-2.5 px-3 w-28 text-center">Serializado</th>
                  <th className="py-2.5 px-3 w-28 text-right">Saldo Atual</th>
                  <th className="py-2.5 px-3 w-32 text-right">Aplicado (RAM)</th>
                  <th className="py-2.5 px-3 w-36 text-center">Controle no App</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filtered.map((m) => (
                  <tr key={m.id} className="hover:bg-muted/30 transition-colors">
                    <td className="py-2 px-3 font-mono font-semibold">{m.code}</td>
                    <td className="py-2 px-3 font-medium text-foreground">{m.name}</td>
                    <td className="py-2 px-3 text-muted-foreground">
                      {m.department_name || "—"}
                    </td>
                    <td className="py-2 px-3 text-center font-mono">{m.unit_symbol}</td>
                    <td className="py-2 px-3 text-center">
                      {m.has_serial_number ? "Sim" : "Não"}
                    </td>
                    <td className="py-2 px-3 text-right font-mono font-semibold">
                      {formatQty(m.total_balance)}
                    </td>
                    <td className="py-2 px-3 text-right font-mono text-sky-600 dark:text-sky-400">
                      {formatQty(m.applied_ram_qty)}
                    </td>
                    <td className="py-2 px-3 text-center">
                      <div className="inline-flex items-center justify-center">
                        <Switch
                          checked={m.app_control_enabled}
                          onCheckedChange={(checked) => handleToggleAppControl(m, checked)}
                        />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>
    </div>
  );
}

export default SuprimentosAplicacoesView;
