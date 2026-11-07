import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconClock,
  IconEdit,
  IconFileCheck,
  IconPlus,
  IconRefresh,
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
import { MaskedInput } from "@/components/ui/masked-input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import {
  SuprimentosBootstrapResponse,
  SuprimentosRfoCheck,
  brDateToIso,
  fetchSuprimentosBootstrap,
  formatPhysicalDepotLabel,
  formatQty,
  isoToBrDate,
} from "../suprimentos_saldos/suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_auditoria_rfo",
  appId: "suprimentos",
  slug: "auditoria-ram",
  aliases: ["auditoria-rfo", "stock_check_rfo", "ram", "rfo", "auditoria-baixas"],
  label: "Auditoria de RAM",
  icon: IconFileCheck,
  category: "addon" as const,
  order: 70,
  showInSidebar: true,
};

const RFO_SITUATIONS: Record<string, { label: string; dot: string }> = {
  RECEIVED: { label: "Recebido pelo Técnico", dot: "bg-sky-500" },
  APPLIED: { label: "Baixado em Campo (RAM)", dot: "bg-amber-500" },
  RECONCILED: { label: "Conciliado no Estoque", dot: "bg-indigo-500" },
  VERIFIED: { label: "Conferido & Auditado", dot: "bg-emerald-500" },
  PENDING: { label: "Pendente de Baixa", dot: "bg-destructive" },
};

export function SuprimentosAuditoriaRfoView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [situationFilter, setSituationFilter] = useState("ALL");

  const [modalOpen, setModalOpen] = useState(false);
  const [editingRfo, setEditingRfo] = useState<SuprimentosRfoCheck | null>(null);
  const [workOrderRef, setWorkOrderRef] = useState("");
  const [materialId, setMaterialId] = useState("");
  const [depotId, setDepotId] = useState("");
  const [technicianId, setTechnicianId] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [serialNumber, setSerialNumber] = useState("");
  const [qtyReceived, setQtyReceived] = useState("1");
  const [qtyApplied, setQtyApplied] = useState("1");
  const [qtyReconciled, setQtyReconciled] = useState("1");
  const [situation, setSituation] = useState("APPLIED");
  const [checkDateBr, setCheckDateBr] = useState(() =>
    isoToBrDate(new Date().toISOString().slice(0, 10))
  );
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

  const rfoChecks = data?.rfo_checks || [];
  const materials = data?.materials || [];
  const depots = data?.depots || [];
  const physicalDepots = useMemo(
    () => depots.filter((d) => d.position_level === 3),
    [depots]
  );
  const persons = data?.persons || [];
  const departments = data?.departments || [];

  const filteredRfo = useMemo(() => {
    const q = search.trim().toLowerCase();
    return rfoChecks.filter((r) => {
      if (situationFilter !== "ALL" && r.situation !== situationFilter) return false;
      if (!q) return true;
      return (
        r.protocol.toLowerCase().includes(q) ||
        r.work_order_ref.toLowerCase().includes(q) ||
        r.material_name.toLowerCase().includes(q) ||
        r.material_code.toLowerCase().includes(q) ||
        (r.serial_number || "").toLowerCase().includes(q) ||
        (r.technician_person_name || "").toLowerCase().includes(q)
      );
    });
  }, [rfoChecks, situationFilter, search]);

  const openModal = (item?: SuprimentosRfoCheck) => {
    if (item) {
      setEditingRfo(item);
      setWorkOrderRef(item.work_order_ref);
      setMaterialId(item.material_id);
      setDepotId(item.depot_id || "");
      setTechnicianId(item.technician_person_id || "");
      setDepartmentId(item.department_id || "");
      setSerialNumber(item.serial_number || "");
      setQtyReceived(String(item.quantity_received));
      setQtyApplied(String(item.quantity_applied));
      setQtyReconciled(String(item.quantity_reconciled));
      setSituation(item.situation);
      setCheckDateBr(isoToBrDate(item.check_date));
      setNotes(item.notes || "");
    } else {
      setEditingRfo(null);
      setWorkOrderRef("");
      setMaterialId(materials[0]?.id || "");
      setDepotId(physicalDepots[0]?.id || "");
      setTechnicianId("");
      setDepartmentId(departments[0]?.id || "");
      setSerialNumber("");
      setQtyReceived("1");
      setQtyApplied("1");
      setQtyReconciled("0");
      setSituation("APPLIED");
      setCheckDateBr(isoToBrDate(new Date().toISOString().slice(0, 10)));
      setNotes("");
    }
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id || !materialId || !workOrderRef.trim()) return;
    setSaving(true);
    try {
      const payload = {
        work_order_ref: workOrderRef.trim(),
        material_id: materialId,
        depot_id: depotId || null,
        technician_person_id: technicianId || null,
        department_id: departmentId || null,
        serial_number: serialNumber.trim() || null,
        quantity_received: Number(qtyReceived || 0),
        quantity_applied: Number(qtyApplied || 0),
        quantity_reconciled: Number(qtyReconciled || 0),
        situation,
        source_type: "MANUAL",
        check_date: brDateToIso(checkDateBr) || new Date().toISOString().slice(0, 10),
        notes: notes.trim() || null,
      };
      if (editingRfo) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/rfo-checks/${editingRfo.id}`,
          payload
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/rfo-checks`,
          payload
        );
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (r: SuprimentosRfoCheck) => {
    if (!activeWorkspace?.id) return;
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/rfo-checks/${r.id}`
    );
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Auditoria de RAM"
        subtitle="Conferência e conciliação de materiais aplicados em campo."
        count={filteredRfo.length}
        countLabel="registros"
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
              <span>Registrar Baixa RAM</span>
            </Button>
          </div>
        }
      />

      <KpiGrid cols={4}>
        <KpiCard
          label="Total de Baixas RAM"
          value={rfoChecks.length}
          icon={<IconFileCheck size={18} />}
          variant="default"
        />
        <KpiCard
          label="Qtd. Aplicada em Campo"
          value={formatQty(data?.kpis.rfo_total_applied || 0)}
          icon={<IconFileCheck size={18} />}
          variant="info"
        />
        <KpiCard
          label="Qtd. Conciliada / Conferida"
          value={formatQty(data?.kpis.rfo_total_reconciled || 0)}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Pendentes de Auditoria"
          value={rfoChecks.filter((r) => r.situation === "PENDING").length}
          icon={<IconClock size={18} />}
          variant="danger"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por protocolo RAM, Ordem de Serviço (OS), material, serial ou técnico..."
        onReset={() => {
          setSearch("");
          setSituationFilter("ALL");
        }}
      >
        <div className="inline-flex flex-wrap rounded-md border border-border bg-muted/30 p-0.5 text-xs">
          {[
            { id: "ALL", label: "Todos" },
            { id: "APPLIED", label: "Baixados" },
            { id: "RECONCILED", label: "Conciliados" },
            { id: "VERIFIED", label: "Auditados" },
            { id: "PENDING", label: "Pendentes" },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setSituationFilter(t.id)}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                situationFilter === t.id
                  ? "bg-background text-primary shadow-2xs"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </ListingFilters>

      <DataTableCard>
        {filteredRfo.length === 0 ? (
          <EmptyState
            icon={<IconFileCheck size={28} />}
            title="Nenhum registro de auditoria de RAM"
            description="Registre ou audite as baixas de materiais aplicadas pelos técnicos em Ordens de Serviço."
            action={
              <Button type="button" size="sm" onClick={() => openModal()}>
                <IconPlus size={15} />
                <span>Registrar Baixa RAM</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-32">Protocolo / OS</th>
                  <th className="py-2.5 px-3 w-28">Data</th>
                  <th className="py-2.5 px-3">Material Aplicado</th>
                  <th className="py-2.5 px-3">Técnico / Depósito</th>
                  <th className="py-2.5 px-3 w-24 text-right">Aplicado</th>
                  <th className="py-2.5 px-3 w-24 text-right">Conciliado</th>
                  <th className="py-2.5 px-3 w-48">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredRfo.map((r) => {
                  const st = RFO_SITUATIONS[r.situation] || {
                    label: r.situation,
                    dot: "bg-sky-500",
                  };
                  return (
                    <tr key={r.id} className="hover:bg-muted/30 transition-colors">
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openModal(r)}
                          >
                            Auditar / Editar
                          </ActionMenuItem>
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => handleDelete(r)}
                          >
                            Excluir Registro
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 font-mono font-semibold">
                        <div>{r.work_order_ref}</div>
                        <div className="text-[10px] text-muted-foreground">{r.protocol}</div>
                      </td>
                      <td className="py-2 px-3 font-mono">{isoToBrDate(r.check_date)}</td>
                      <td className="py-2 px-3">
                        <div className="font-medium">{r.material_name}</div>
                        <div className="text-[11px] text-muted-foreground font-mono">
                          {r.material_code}
                          {r.serial_number ? ` • S/N: ${r.serial_number}` : ""}
                        </div>
                      </td>
                      <td className="py-2 px-3 text-muted-foreground">
                        <div>{r.technician_person_name || "—"}</div>
                        {r.depot_name && <div className="text-[10px]">{r.depot_name}</div>}
                      </td>
                      <td className="py-2 px-3 text-right font-mono font-semibold">
                        {formatQty(r.quantity_applied)} {r.unit_symbol}
                      </td>
                      <td className="py-2 px-3 text-right font-mono">
                        {formatQty(r.quantity_reconciled)} {r.unit_symbol}
                      </td>
                      <td className="py-2 px-3">
                        <span className="inline-flex items-center gap-1.5 font-medium">
                          <span className={`h-2 w-2 rounded-full ${st.dot}`} />
                          {st.label}
                        </span>
                      </td>
                    </tr>
                  );
                })}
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
                {editingRfo ? "Auditar Baixa RAM" : "Registrar Baixa em Campo (RAM)"}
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
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Ordem de Serviço / RAM *</label>
                  <ClearableInput
                    value={workOrderRef}
                    onChange={(e) => setWorkOrderRef(e.target.value)}
                    onClear={() => setWorkOrderRef("")}
                    placeholder="Ex.: OS-2026-4410"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Data da Baixa (DD/MM/AAAA)</label>
                  <MaskedInput
                    mask="date"
                    value={checkDateBr}
                    onChange={(e) => setCheckDateBr(e.target.value)}
                    placeholder="DD/MM/AAAA"
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Material Aplicado *</label>
                <SearchableSelect
                  value={materialId}
                  onChange={setMaterialId}
                  options={materials.map((m) => ({
                    value: m.id,
                    label: `${m.code} — ${m.name}`,
                  }))}
                />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Técnico Responsável (Pessoas)</label>
                  <SearchableSelect
                    value={technicianId}
                    onChange={setTechnicianId}
                    options={[
                      { value: "", label: "— Nenhum —" },
                      ...persons.map((p) => ({
                        value: p.id,
                        label: `#${p.code} ${p.name}`,
                      })),
                    ]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Depósito Físico / Viatura</label>
                  <SearchableSelect
                    value={depotId}
                    onChange={setDepotId}
                    options={[
                      { value: "", label: "— Nenhum —" },
                      ...physicalDepots.map((d) => ({
                        value: d.id,
                        label: formatPhysicalDepotLabel(d),
                      })),
                    ]}
                  />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Qtd. Recebida</label>
                  <ClearableInput
                    type="number"
                    step="0.01"
                    value={qtyReceived}
                    onChange={(e) => setQtyReceived(e.target.value)}
                    onClear={() => setQtyReceived("0")}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Qtd. Aplicada</label>
                  <ClearableInput
                    type="number"
                    step="0.01"
                    value={qtyApplied}
                    onChange={(e) => setQtyApplied(e.target.value)}
                    onClear={() => setQtyApplied("1")}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Qtd. Conciliada</label>
                  <ClearableInput
                    type="number"
                    step="0.01"
                    value={qtyReconciled}
                    onChange={(e) => setQtyReconciled(e.target.value)}
                    onClear={() => setQtyReconciled("0")}
                  />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Número de Série (Opcional)</label>
                  <ClearableInput
                    value={serialNumber}
                    onChange={(e) => setSerialNumber(e.target.value)}
                    onClear={() => setSerialNumber("")}
                    placeholder="S/N aplicado..."
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Situação da Auditoria</label>
                  <SearchableSelect
                    value={situation}
                    onChange={setSituation}
                    options={Object.entries(RFO_SITUATIONS).map(([k, v]) => ({
                      value: k,
                      label: v.label,
                    }))}
                  />
                </div>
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
                {saving ? "Salvando..." : "Salvar Auditoria"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export default SuprimentosAuditoriaRfoView;
