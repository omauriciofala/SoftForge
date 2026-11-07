import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAlertTriangle,
  IconBarcode,
  IconCheck,
  IconEdit,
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
import { SearchableSelect } from "@/components/ui/searchable-select";
import {
  SuprimentosBootstrapResponse,
  SuprimentosSerial,
  fetchSuprimentosBootstrap,
  formatPhysicalDepotLabel,
} from "../suprimentos_saldos/suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_seriais",
  appId: "suprimentos",
  slug: "seriais",
  aliases: ["stock_serials", "estoque-serializado", "numeros-de-serie"],
  label: "Estoque Serializado",
  icon: IconBarcode,
  category: "addon" as const,
  order: 40,
  showInSidebar: true,
};

const SERIAL_STATUS_LABELS: Record<string, { label: string; dot: string }> = {
  AVAILABLE: { label: "Disponível em Estoque", dot: "bg-emerald-500" },
  IN_TRANSIT: { label: "Em Trânsito", dot: "bg-sky-500" },
  APPLIED_FIELD: { label: "Aplicado em Campo", dot: "bg-indigo-500" },
  APPLIED_RAM: { label: "Baixado no RAM", dot: "bg-violet-500" },
  DEFECTIVE: { label: "Defeito / Quarentena", dot: "bg-destructive" },
  DISCARDED: { label: "Descarte / RMA", dot: "bg-muted-foreground" },
};

export function SuprimentosSeriaisView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");

  // Modal CRUD
  const [modalOpen, setModalOpen] = useState(false);
  const [editingSerial, setEditingSerial] = useState<SuprimentosSerial | null>(null);
  const [materialId, setMaterialId] = useState("");
  const [depotId, setDepotId] = useState("");
  const [serialNumber, setSerialNumber] = useState("");
  const [macAddress, setMacAddress] = useState("");
  const [batchNumber, setBatchNumber] = useState("");
  const [statusVal, setStatusVal] = useState("AVAILABLE");
  const [holderPersonId, setHolderPersonId] = useState("");
  const [workOrderRef, setWorkOrderRef] = useState("");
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

  const serials = data?.serials || [];
  const materials = data?.materials || [];
  const depots = data?.depots || [];
  const physicalDepots = useMemo(
    () => depots.filter((d) => d.position_level === 3),
    [depots]
  );
  const persons = data?.persons || [];

  const filteredSerials = useMemo(() => {
    const q = search.trim().toLowerCase();
    return serials.filter((s) => {
      if (statusFilter !== "ALL" && s.status !== statusFilter) return false;
      if (!q) return true;
      return (
        s.serial_number.toLowerCase().includes(q) ||
        (s.mac_address || "").toLowerCase().includes(q) ||
        s.material_name.toLowerCase().includes(q) ||
        s.material_code.toLowerCase().includes(q) ||
        (s.depot_name || "").toLowerCase().includes(q) ||
        (s.holder_person_name || "").toLowerCase().includes(q) ||
        (s.work_order_ref || "").toLowerCase().includes(q)
      );
    });
  }, [serials, statusFilter, search]);

  const openModal = (sr?: SuprimentosSerial) => {
    if (sr) {
      setEditingSerial(sr);
      setMaterialId(sr.material_id);
      setDepotId(sr.depot_id || "");
      setSerialNumber(sr.serial_number);
      setMacAddress(sr.mac_address || "");
      setBatchNumber(sr.batch_number || "");
      setStatusVal(sr.status);
      setHolderPersonId(sr.holder_person_id || "");
      setWorkOrderRef(sr.work_order_ref || "");
      setNotes(sr.notes || "");
    } else {
      setEditingSerial(null);
      setMaterialId(materials[0]?.id || "");
      setDepotId(physicalDepots[0]?.id || "");
      setSerialNumber("");
      setMacAddress("");
      setBatchNumber("");
      setStatusVal("AVAILABLE");
      setHolderPersonId("");
      setWorkOrderRef("");
      setNotes("");
    }
    setModalOpen(true);
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id || !materialId || !serialNumber.trim()) return;
    setSaving(true);
    try {
      const payload = {
        material_id: materialId,
        depot_id: depotId || null,
        serial_number: serialNumber.trim(),
        mac_address: macAddress.trim() || null,
        batch_number: batchNumber.trim() || null,
        status: statusVal,
        holder_person_id: holderPersonId || null,
        work_order_ref: workOrderRef.trim() || null,
        notes: notes.trim() || null,
      };
      if (editingSerial) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/serials/${editingSerial.id}`,
          payload
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/serials`,
          payload
        );
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (sr: SuprimentosSerial) => {
    if (!activeWorkspace?.id) return;
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/serials/${sr.id}`
    );
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Estoque Serializado"
        subtitle="Rastreabilidade unitária de números de série, MAC e custódia."
        count={filteredSerials.length}
        countLabel="seriais"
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
              <span>Registrar Serial</span>
            </Button>
          </div>
        }
      />

      <KpiGrid cols={4}>
        <KpiCard
          label="Total de Seriais"
          value={serials.length}
          icon={<IconBarcode size={18} />}
          variant="default"
        />
        <KpiCard
          label="Disponíveis em Estoque"
          value={serials.filter((s) => s.status === "AVAILABLE").length}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Aplicados em Campo / RAM"
          value={
            serials.filter((s) => s.status === "APPLIED_FIELD" || s.status === "APPLIED_RAM")
              .length
          }
          icon={<IconBarcode size={18} />}
          variant="info"
        />
        <KpiCard
          label="Defeito / Quarentena / RMA"
          value={
            serials.filter((s) => s.status === "DEFECTIVE" || s.status === "DISCARDED").length
          }
          icon={<IconAlertTriangle size={18} />}
          variant="danger"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por número de série, MAC, material, depósito ou técnico..."
        onReset={() => {
          setSearch("");
          setStatusFilter("ALL");
        }}
      >
        <div className="inline-flex flex-wrap rounded-md border border-border bg-muted/30 p-0.5 text-xs">
          {[
            { id: "ALL", label: "Todos" },
            { id: "AVAILABLE", label: "Disponíveis" },
            { id: "APPLIED_FIELD", label: "Aplicados" },
            { id: "APPLIED_RAM", label: "Baixados RAM" },
            { id: "DEFECTIVE", label: "Defeito / RMA" },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setStatusFilter(t.id)}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                statusFilter === t.id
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
        {filteredSerials.length === 0 ? (
          <EmptyState
            icon={<IconBarcode size={28} />}
            title="Nenhum número de série registrado"
            description="Cadastre seriais manualmente ou informe os números de série ao lançar uma Movimentação de Entrada."
            action={
              <Button type="button" size="sm" onClick={() => openModal()}>
                <IconPlus size={15} />
                <span>Registrar Serial</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-44">Número de Série / MAC</th>
                  <th className="py-2.5 px-3">Material / Equipamento</th>
                  <th className="py-2.5 px-3">Depósito Atual</th>
                  <th className="py-2.5 px-3">Custódia / OS</th>
                  <th className="py-2.5 px-3 w-48">Situação</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredSerials.map((sr) => {
                  const stInfo = SERIAL_STATUS_LABELS[sr.status] || {
                    label: sr.status,
                    dot: "bg-sky-500",
                  };
                  return (
                    <tr key={sr.id} className="hover:bg-muted/30 transition-colors">
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openModal(sr)}
                          >
                            Editar / Alterar Status
                          </ActionMenuItem>
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => handleDelete(sr)}
                          >
                            Excluir Serial
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 font-mono font-semibold text-foreground">
                        <div>{sr.serial_number}</div>
                        {sr.mac_address && (
                          <div className="text-[10px] text-muted-foreground">
                            MAC: {sr.mac_address}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-3">
                        <div className="font-medium">{sr.material_name}</div>
                        <div className="text-[11px] text-muted-foreground font-mono">
                          {sr.material_code}
                        </div>
                      </td>
                      <td className="py-2 px-3">{sr.depot_name || "—"}</td>
                      <td className="py-2 px-3 text-muted-foreground">
                        <div>{sr.holder_person_name || "—"}</div>
                        {sr.work_order_ref && (
                          <div className="text-[10px] font-mono">OS: {sr.work_order_ref}</div>
                        )}
                      </td>
                      <td className="py-2 px-3">
                        <span className="inline-flex items-center gap-1.5 font-medium">
                          <span className={`h-2 w-2 rounded-full ${stInfo.dot}`} />
                          {stInfo.label}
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
                {editingSerial ? "Editar Número de Série" : "Registrar Número de Série"}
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
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Material / Equipamento *</label>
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
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Número de Série (S/N) *</label>
                  <ClearableInput
                    value={serialNumber}
                    onChange={(e) => setSerialNumber(e.target.value)}
                    onClear={() => setSerialNumber("")}
                    placeholder="Ex.: HWTC12345678"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Endereço MAC</label>
                  <ClearableInput
                    value={macAddress}
                    onChange={(e) => setMacAddress(e.target.value)}
                    onClear={() => setMacAddress("")}
                    placeholder="Ex.: AA:BB:CC:DD:EE:FF"
                  />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Depósito Físico Atual</label>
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
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Situação</label>
                  <SearchableSelect
                    value={statusVal}
                    onChange={setStatusVal}
                    options={Object.entries(SERIAL_STATUS_LABELS).map(([k, v]) => ({
                      value: k,
                      label: v.label,
                    }))}
                  />
                </div>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Técnico / Detentor (Pessoas)</label>
                  <SearchableSelect
                    value={holderPersonId}
                    onChange={setHolderPersonId}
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
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Ordem de Serviço / Protocolo</label>
                  <ClearableInput
                    value={workOrderRef}
                    onChange={(e) => setWorkOrderRef(e.target.value)}
                    onClear={() => setWorkOrderRef("")}
                    placeholder="Ex.: OS-2026-881"
                  />
                </div>
              </div>
              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Observações</label>
                <ClearableInput
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  onClear={() => setNotes("")}
                  placeholder="Observações do serial..."
                />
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
                {saving ? "Salvando..." : "Salvar Serial"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export default SuprimentosSeriaisView;
