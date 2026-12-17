import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconCoins,
  IconEdit,
  IconPercentage,
  IconPlus,
  IconRefresh,
  IconTools,
  IconTrash,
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
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import {
  SuprimentosBootstrapResponse,
  SuprimentosServiceItem,
  fetchSuprimentosBootstrap,
  formatCurrencyBRL,
} from "../suprimentos_saldos/suprimentosApi";

export { FEATURE_META } from "./meta";

const LPU_TYPE_OPTIONS = [
  { value: "1", label: "1 — LPU Padrão" },
  { value: "2", label: "2 — Serviço Adicional" },
  { value: "0", label: "0 — Geral" },
];

export function SuprimentosServicosView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [requesterFilter, setRequesterFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "inactive">("all");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [editingSrv, setEditingSrv] = useState<SuprimentosServiceItem | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [shortName, setShortName] = useState("");
  const [detail, setDetail] = useState("");
  const [unitId, setUnitId] = useState("");
  const [unitLabel, setUnitLabel] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [requesterPersonId, setRequesterPersonId] = useState("");
  const [lpuTypeId, setLpuTypeId] = useState("");
  const [unitPrice, setUnitPrice] = useState("0");
  const [targetPercent, setTargetPercent] = useState("0");
  const [workerPrice, setWorkerPrice] = useState("0");
  const [taxCode, setTaxCode] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    if (!activeWorkspace?.id) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchSuprimentosBootstrap(activeWorkspace.id);
      setData(res);
    } catch {
      setErrorMsg("Não foi possível carregar o catálogo de serviços LPU.");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace?.id]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const services = data?.services || [];
  const units = data?.units || [];
  const departments = data?.departments || [];
  const persons = data?.persons || [];

  const requesterOptions = useMemo(() => {
    if (data?.requesters && data.requesters.length > 0) {
      return data.requesters.map((r) => ({
        value: r.id,
        label: r.name,
        subtitle: r.subtitle || undefined,
      }));
    }
    const reqPersons = persons.filter((p) => p.is_requester);
    const base = reqPersons.length > 0 ? reqPersons : persons;
    return base.map((p) => ({
      value: p.id,
      label: p.profile_name?.trim() || p.name,
      subtitle: p.is_requester ? "Solicitante" : undefined,
    }));
  }, [data?.requesters, persons]);

  const filteredServices = useMemo(() => {
    const q = search.trim().toLowerCase();
    return services.filter((s) => {
      if (statusFilter === "active" && !s.is_active) return false;
      if (statusFilter === "inactive" && s.is_active) return false;
      if (requesterFilter && (s.requester_person_id || "") !== requesterFilter) return false;
      if (!q) return true;
      return (
        s.name.toLowerCase().includes(q) ||
        s.code.toLowerCase().includes(q) ||
        (s.detail || "").toLowerCase().includes(q) ||
        (s.short_name || "").toLowerCase().includes(q) ||
        (s.tax_code || "").toLowerCase().includes(q) ||
        (s.department_name || "").toLowerCase().includes(q) ||
        (s.requester_person_name || "").toLowerCase().includes(q)
      );
    });
  }, [services, search, requesterFilter, statusFilter]);

  const avgPrice = useMemo(() => {
    if (services.length === 0) return 0;
    return services.reduce((acc, s) => acc + Number(s.unit_price || 0), 0) / services.length;
  }, [services]);

  const avgWorkerPrice = useMemo(() => {
    if (services.length === 0) return 0;
    return services.reduce((acc, s) => acc + Number(s.worker_price || 0), 0) / services.length;
  }, [services]);

  const handleUnitPriceChange = (raw: string) => {
    setUnitPrice(raw);
    const price = Number(raw || 0);
    const pct = Number(targetPercent || 0);
    if (!Number.isNaN(price) && !Number.isNaN(pct)) {
      setWorkerPrice(((price * pct) / 100).toFixed(2));
    }
  };

  const handleTargetPercentChange = (raw: string) => {
    setTargetPercent(raw);
    const price = Number(unitPrice || 0);
    const pct = Number(raw || 0);
    if (!Number.isNaN(price) && !Number.isNaN(pct)) {
      setWorkerPrice(((price * pct) / 100).toFixed(2));
    }
  };

  const handleUnitSelect = (nextUnitId: string) => {
    setUnitId(nextUnitId);
    const found = units.find((u) => u.id === nextUnitId);
    if (found && !unitLabel.trim()) {
      setUnitLabel(found.symbol);
    }
  };

  const openModal = (srv?: SuprimentosServiceItem) => {
    setErrorMsg(null);
    if (srv) {
      setEditingSrv(srv);
      setCode(srv.code);
      setName(srv.name);
      setShortName(srv.short_name || "");
      setDetail(srv.detail || "");
      setUnitId(srv.unit_id || "");
      setUnitLabel(srv.unit_label || srv.unit_symbol || "");
      setDepartmentId(srv.department_id || "");
      setRequesterPersonId(srv.requester_person_id || "");
      setLpuTypeId(String(srv.lpu_type_id ?? 1));
      setUnitPrice(String(srv.unit_price ?? 0));
      setTargetPercent(String(srv.target_percent ?? 50));
      setWorkerPrice(String(srv.worker_price ?? 0));
      setTaxCode(srv.tax_code || "");
      setIsActive(srv.is_active);
      setNotes(srv.notes || "");
    } else {
      setEditingSrv(null);
      setCode("");
      setName("");
      setShortName("");
      setDetail("");
      const svUnit = units.find((u) => u.symbol === "SV") || units[0];
      setUnitId(svUnit?.id || "");
      setUnitLabel(svUnit?.symbol || "SV");
      setDepartmentId(departments[0]?.id || "");
      setRequesterPersonId("");
      setLpuTypeId("1");
      setUnitPrice("0");
      setTargetPercent("50");
      setWorkerPrice("0");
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
    setErrorMsg(null);
    try {
      const payload = {
        code: code.trim() || null,
        name: name.trim(),
        short_name: shortName.trim() || null,
        detail: detail.trim() || null,
        unit_id: unitId || null,
        unit_label: unitLabel.trim() || null,
        department_id: departmentId || null,
        requester_person_id: requesterPersonId || null,
        lpu_type_id: Number(lpuTypeId !== "" ? lpuTypeId : 1),
        unit_price: Number(unitPrice || 0),
        target_percent: Number(targetPercent || 0),
        worker_price: Number(workerPrice || 0),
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
    } catch {
      setErrorMsg("Erro ao salvar serviço LPU. Verifique os dados e tente novamente.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (srv: SuprimentosServiceItem) => {
    if (!activeWorkspace?.id) return;
    setErrorMsg(null);
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/services/${srv.id}`
      );
      await loadData();
    } catch {
      setErrorMsg("Não foi possível excluir o serviço selecionado.");
    }
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Catálogo de Serviços (LPU)"
        subtitle="Serviços técnicos, atividades operacionais e valores LPU."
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

      {errorMsg && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs text-destructive">
          {errorMsg}
        </div>
      )}

      <KpiGrid cols={4}>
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
          label="Valor Médio Empresa"
          value={formatCurrencyBRL(avgPrice)}
          icon={<IconCoins size={18} />}
          variant="info"
        />
        <KpiCard
          label="Repasse Médio Técnico"
          value={formatCurrencyBRL(avgWorkerPrice)}
          icon={<IconPercentage size={18} />}
          variant="warning"
        />
      </KpiGrid>

      <ListingFilters
        tabs={[
          { id: "all", label: "Todos", count: services.length },
          { id: "active", label: "Ativos", count: services.filter((s) => s.is_active).length },
          { id: "inactive", label: "Inativos", count: services.filter((s) => !s.is_active).length },
        ]}
        activeTab={statusFilter}
        onTabChange={(id) => setStatusFilter(id as "all" | "active" | "inactive")}
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por código, descrição, detalhe técnico, solicitante ou setor..."
        tableKey="suprimentos_servicos"
        rightSlot={
          <div className="w-56">
            <SearchableSelect
              value={requesterFilter}
              onChange={setRequesterFilter}
              placeholder="Todos solicitantes..."
              triggerClassName="h-8 text-xs"
              options={[
                { value: "", label: "Todos os Solicitantes" },
                ...requesterOptions,
              ]}
            />
          </div>
        }
      />

      <DataTableCard tableKey="suprimentos_servicos">
        {filteredServices.length === 0 ? (
          <EmptyState
            icon={<IconTools size={28} />}
            title="Nenhum serviço encontrado"
            description="Cadastre os serviços técnicos, instalações, fusões e atividades de LPU."
            action={
              <Button type="button" size="sm" onClick={() => openModal()}>
                <IconPlus size={15} />
                <span>Novo Serviço</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-32">Código</th>
                  <th className="py-2.5 px-3">Descrição do Serviço</th>
                  <th className="py-2.5 px-3 w-48">Solicitante / Setor</th>
                  <th className="py-2.5 px-3 w-16 text-center">UN</th>
                  <th className="py-2.5 px-3 w-32 text-right">Valor Empresa</th>
                  <th className="py-2.5 px-3 w-40 text-right">% Repasse / Técnico</th>
                  <th className="py-2.5 px-3 w-28">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredServices.map((srv) => {
                  const pct = Number(srv.target_percent ?? 0);
                  const wPrice = Number(srv.worker_price ?? 0);
                  return (
                    <tr key={srv.id} className="hover:bg-muted/30 transition-colors">
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openModal(srv)}
                          >
                            Editar
                          </ActionMenuItem>
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => handleDelete(srv)}
                          >
                            Excluir
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 font-mono font-semibold text-primary">
                        <div>{srv.code}</div>
                        {srv.tax_code && (
                          <div className="text-[10px] font-normal text-muted-foreground">
                            Fiscal: {srv.tax_code}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-3">
                        <div className="font-medium text-foreground">{srv.name}</div>
                        {(srv.detail || srv.short_name) && (
                          <div className="text-[11px] text-muted-foreground line-clamp-2 mt-0.5">
                            {srv.detail || srv.short_name}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-3">
                        <div className="font-medium text-foreground truncate max-w-[180px]">
                          {srv.requester_person_name || srv.department_name || "—"}
                        </div>
                        {srv.requester_person_name && srv.department_name && (
                          <div className="text-[11px] text-muted-foreground truncate max-w-[180px]">
                            {srv.department_name}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-3 text-center font-mono">
                        {srv.unit_label || srv.unit_symbol || "UN"}
                      </td>
                      <td className="py-2 px-3 text-right font-mono font-semibold">
                        {formatCurrencyBRL(srv.unit_price)}
                      </td>
                      <td className="py-2 px-3 text-right font-mono">
                        <div className="font-semibold text-foreground">
                          {formatCurrencyBRL(wPrice)}
                        </div>
                        <div className="text-[10px] text-muted-foreground">
                          {pct.toFixed(1).replace(/\.0$/, "")}% repasse
                        </div>
                      </td>
                      <td className="py-2 px-3">
                        <StatusBadge variant={srv.is_active ? "success" : "neutral"} dot>
                          {srv.is_active ? "Ativo" : "Inativo"}
                        </StatusBadge>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editingSrv ? "Editar Serviço LPU" : "Novo Serviço LPU"}
        subtitle="Configure descrição, unidade, solicitante e repasse LPU."
        icon={<IconTools size={18} />}
        size="lg"
        footer={
          <>
            <div className="text-xs text-muted-foreground">
              {Number(unitPrice || 0) > 0 && (
                <span>
                  Repasse estimado:{" "}
                  <strong className="font-mono text-foreground">
                    {formatCurrencyBRL(Number(workerPrice || 0))}
                  </strong>
                </span>
              )}
            </div>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setModalOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" form="lpu-service-form" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="lpu-service-form" onSubmit={handleSave} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Código
              </label>
              <ClearableInput
                value={code}
                onChange={(e) => setCode(e.target.value)}
                onClear={() => setCode("")}
                placeholder="Auto (ex.: LPU-001)"
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Código Fiscal (LC 116 / CNAE)
              </label>
              <ClearableInput
                value={taxCode}
                onChange={(e) => setTaxCode(e.target.value)}
                onClear={() => setTaxCode("")}
                placeholder="Ex.: 07.02 / 14.01"
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Tipo LPU
              </label>
              <SearchableSelect
                value={lpuTypeId}
                onChange={setLpuTypeId}
                clearable={false}
                placeholder="Selecione o tipo..."
                options={LPU_TYPE_OPTIONS}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-2">
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Descrição do Serviço *
              </label>
              <ClearableInput
                value={name}
                onChange={(e) => setName(e.target.value)}
                onClear={() => setName("")}
                placeholder="Ex.: Lançamento de Cabo Óptico Aéreo AS-80"
                required
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Nome Curto
              </label>
              <ClearableInput
                value={shortName}
                onChange={(e) => setShortName(e.target.value)}
                onClear={() => setShortName("")}
                placeholder="Resumo curto"
              />
            </div>
          </div>

          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Detalhe Técnico
            </label>
            <textarea
              rows={3}
              value={detail}
              onChange={(e) => setDetail(e.target.value)}
              placeholder="Especificação técnica, escopo de execução, critérios de medição e entrega..."
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Solicitante
              </label>
              <SearchableSelect
                value={requesterPersonId}
                onChange={setRequesterPersonId}
                placeholder="Selecione o solicitante..."
                options={[
                  { value: "", label: "— Global / Todos —" },
                  ...requesterOptions,
                ]}
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Departamento / Setor
              </label>
              <SearchableSelect
                value={departmentId}
                onChange={setDepartmentId}
                placeholder="Selecione o setor..."
                options={[
                  { value: "", label: "— Nenhum —" },
                  ...departments.map((d) => ({ value: d.id, label: d.name })),
                ]}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Unidade de Medida
              </label>
              <SearchableSelect
                value={unitId}
                onChange={handleUnitSelect}
                options={units.map((u) => ({
                  value: u.id,
                  label: `${u.symbol} — ${u.name}`,
                }))}
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Rótulo UN (LPU)
              </label>
              <ClearableInput
                value={unitLabel}
                onChange={(e) => setUnitLabel(e.target.value)}
                onClear={() => setUnitLabel("")}
                placeholder="Ex.: SV, M, UN, PT"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 rounded-lg border border-border bg-muted/20 p-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Valor Empresa (R$)
              </label>
              <ClearableInput
                type="number"
                step="0.01"
                min="0"
                value={unitPrice}
                onChange={(e) => handleUnitPriceChange(e.target.value)}
                onClear={() => handleUnitPriceChange("0")}
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                % Repasse Técnico
              </label>
              <ClearableInput
                type="number"
                step="0.01"
                min="0"
                value={targetPercent}
                onChange={(e) => handleTargetPercentChange(e.target.value)}
                onClear={() => handleTargetPercentChange("0")}
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Valor Técnico (R$)
              </label>
              <ClearableInput
                type="number"
                step="0.01"
                min="0"
                value={workerPrice}
                onChange={(e) => setWorkerPrice(e.target.value)}
                onClear={() => setWorkerPrice("0")}
              />
            </div>
          </div>

          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Observações
            </label>
            <ClearableInput
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              onClear={() => setNotes("")}
              placeholder="Anotações internas sobre precificação ou contrato..."
            />
          </div>

          <div className="flex items-center justify-between rounded-lg border border-border p-3">
            <div>
              <div className="text-xs font-medium text-foreground">Serviço Ativo</div>
              <div className="text-[11px] text-muted-foreground">
                Disponível para seleção em acionamentos e faturamento LPU.
              </div>
            </div>
            <Switch checked={isActive} onCheckedChange={setIsActive} />
          </div>
        </form>
      </Modal>
    </div>
  );
}

export default SuprimentosServicosView;
