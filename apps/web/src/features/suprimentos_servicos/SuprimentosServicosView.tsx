import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconCoins,
  IconEdit,
  IconPlus,
  IconRefresh,
  IconTools,
  IconTrash,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ActionMenu, ActionMenuDivider, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard } from "@/components/ui/data-table-card";
import { EmptyState } from "@/components/ui/empty-state";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import {
  SuprimentosBootstrapResponse,
  SuprimentosServiceItem,
  fetchSuprimentosBootstrap,
  formatCurrencyBRL,
} from "../suprimentos_saldos/suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_servicos",
  appId: "suprimentos",
  slug: "servicos",
  aliases: ["services", "catalogo-servicos"],
  label: "Catálogo de Serviços",
  icon: IconTools,
  category: "addon" as const,
  order: 60,
  showInSidebar: true,
};

export function SuprimentosServicosView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");

  const [modalOpen, setModalOpen] = useState(false);
  const [editingSrv, setEditingSrv] = useState<SuprimentosServiceItem | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [shortName, setShortName] = useState("");
  const [unitId, setUnitId] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [unitPrice, setUnitPrice] = useState("0");
  const [taxCode, setTaxCode] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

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

  const services = data?.services || [];
  const units = data?.units || [];
  const departments = data?.departments || [];

  const filteredServices = useMemo(() => {
    const q = search.trim().toLowerCase();
    return services.filter((s) => {
      if (!q) return true;
      return (
        s.name.toLowerCase().includes(q) ||
        s.code.toLowerCase().includes(q) ||
        (s.short_name || "").toLowerCase().includes(q) ||
        (s.tax_code || "").toLowerCase().includes(q) ||
        (s.department_name || "").toLowerCase().includes(q)
      );
    });
  }, [services, search]);

  const avgPrice = useMemo(() => {
    if (services.length === 0) return 0;
    return services.reduce((acc, s) => acc + Number(s.unit_price || 0), 0) / services.length;
  }, [services]);

  const openModal = (srv?: SuprimentosServiceItem) => {
    if (srv) {
      setEditingSrv(srv);
      setCode(srv.code);
      setName(srv.name);
      setShortName(srv.short_name || "");
      setUnitId(srv.unit_id || "");
      setDepartmentId(srv.department_id || "");
      setUnitPrice(String(srv.unit_price || 0));
      setTaxCode(srv.tax_code || "");
      setIsActive(srv.is_active);
      setNotes(srv.notes || "");
    } else {
      setEditingSrv(null);
      setCode("");
      setName("");
      setShortName("");
      const svUnit = units.find((u) => u.symbol === "SV") || units[0];
      setUnitId(svUnit?.id || "");
      setDepartmentId(departments[0]?.id || "");
      setUnitPrice("0");
      setTaxCode("");
      setIsActive(true);
      setNotes("");
    }
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id || !name.trim()) return;
    setSaving(true);
    try {
      const payload = {
        code: code.trim() || null,
        name: name.trim(),
        short_name: shortName.trim() || null,
        unit_id: unitId || null,
        department_id: departmentId || null,
        unit_price: Number(unitPrice || 0),
        tax_code: taxCode.trim() || null,
        is_active: isActive,
        notes: notes.trim() || null,
      };
      if (editingSrv) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/services/${editingSrv.id}`,
          payload
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/services`,
          payload
        );
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (srv: SuprimentosServiceItem) => {
    if (!activeWorkspace?.id) return;
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/services/${srv.id}`
    );
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Catálogo de Serviços"
        subtitle="Serviços técnicos, atividades operacionais e valores de LPU."
        count={filteredServices.length}
        countLabel="serviços"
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
            <Button type="button" size="sm" onClick={() => openModal()}>
              <IconPlus size={15} />
              <span>Novo Serviço</span>
            </Button>
          </div>
        }
      />

      <KpiGrid cols={3}>
        <KpiCard
          label="Total de Serviços"
          value={services.length}
          icon={<IconTools size={18} />}
          variant="default"
        />
        <KpiCard
          label="Serviços Precificados"
          value={services.filter((s) => s.unit_price > 0).length}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Valor Médio Unitário"
          value={formatCurrencyBRL(avgPrice)}
          icon={<IconCoins size={18} />}
          variant="info"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por código, descrição do serviço, código fiscal ou setor..."
        onReset={() => setSearch("")}
      />

      <DataTableCard>
        {filteredServices.length === 0 ? (
          <EmptyState
            icon={<IconTools size={28} />}
            title="Nenhum serviço cadastrado"
            description="Cadastre os serviços técnicos, instalações, fusões e atividades de campo."
            action={
              <Button type="button" size="sm" onClick={() => openModal()}>
                <IconPlus size={15} />
                <span>Cadastrar Primeiro Serviço</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-36">Código</th>
                  <th className="py-2.5 px-3">Descrição do Serviço</th>
                  <th className="py-2.5 px-3 w-44">Departamento</th>
                  <th className="py-2.5 px-3 w-16 text-center">UN</th>
                  <th className="py-2.5 px-3 w-28">Cód. Fiscal</th>
                  <th className="py-2.5 px-3 w-32 text-right">Valor Unit.</th>
                  <th className="py-2.5 px-3 w-28">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredServices.map((srv) => (
                  <tr key={srv.id} className="hover:bg-muted/30 transition-colors">
                    <td className="py-2 px-3 text-center">
                      <ActionMenu align="left">
                        <ActionMenuItem
                          icon={<IconEdit size={14} />}
                          onClick={() => openModal(srv)}
                        >
                          Editar Serviço
                        </ActionMenuItem>
                        <ActionMenuDivider />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          variant="danger"
                          onClick={() => handleDelete(srv)}
                        >
                          Excluir Serviço
                        </ActionMenuItem>
                      </ActionMenu>
                    </td>
                    <td className="py-2 px-3 font-mono font-semibold">{srv.code}</td>
                    <td className="py-2 px-3">
                      <div className="font-medium text-foreground">{srv.name}</div>
                      {srv.short_name && (
                        <div className="text-[11px] text-muted-foreground">{srv.short_name}</div>
                      )}
                    </td>
                    <td className="py-2 px-3 text-muted-foreground">
                      {srv.department_name || "—"}
                    </td>
                    <td className="py-2 px-3 text-center font-mono">{srv.unit_symbol}</td>
                    <td className="py-2 px-3 font-mono text-muted-foreground">
                      {srv.tax_code || "—"}
                    </td>
                    <td className="py-2 px-3 text-right font-mono font-semibold">
                      {formatCurrencyBRL(srv.unit_price)}
                    </td>
                    <td className="py-2 px-3">
                      <span className="inline-flex items-center gap-1.5">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            srv.is_active ? "bg-emerald-500" : "bg-muted-foreground"
                          }`}
                        />
                        {srv.is_active ? "Ativo" : "Inativo"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      {modalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/50 p-4"
        >
          <form
            onSubmit={handleSave}
            className="w-full max-w-lg rounded-xl border border-border bg-card text-card-foreground shadow-xl overflow-hidden"
          >
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <h3 className="text-sm font-bold">
                {editingSrv ? "Editar Serviço" : "Novo Serviço no Catálogo"}
              </h3>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setModalOpen(false)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>
            <div className="p-5 space-y-3 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Código</label>
                  <ClearableInput
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    onClear={() => setCode("")}
                    placeholder="Auto (ex.: SRV-0001)"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Código Fiscal (LC 116 / CNAE)</label>
                  <ClearableInput
                    value={taxCode}
                    onChange={(e) => setTaxCode(e.target.value)}
                    onClear={() => setTaxCode("")}
                    placeholder="Ex.: 07.02 / 14.01"
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Descrição do Serviço *</label>
                <ClearableInput
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Ex.: Lançamento de Cabo Óptico Aéreo AS-80"
                />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Unidade</label>
                  <SearchableSelect
                    value={unitId}
                    onChange={setUnitId}
                    options={units.map((u) => ({
                      value: u.id,
                      label: `${u.symbol} — ${u.name}`,
                    }))}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Departamento</label>
                  <SearchableSelect
                    value={departmentId}
                    onChange={setDepartmentId}
                    options={[
                      { value: "", label: "— Nenhum —" },
                      ...departments.map((d) => ({ value: d.id, label: d.name })),
                    ]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Valor Unitário (R$)</label>
                  <ClearableInput
                    type="number"
                    step="0.01"
                    value={unitPrice}
                    onChange={(e) => setUnitPrice(e.target.value)}
                    onClear={() => setUnitPrice("0")}
                  />
                </div>
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                <span className="font-semibold">Serviço Ativo</span>
                <Switch checked={isActive} onCheckedChange={setIsActive} />
              </div>
            </div>
            <div className="flex justify-end gap-2 border-t border-border px-5 py-3 bg-muted/20">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setModalOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar Serviço"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export default SuprimentosServicosView;
