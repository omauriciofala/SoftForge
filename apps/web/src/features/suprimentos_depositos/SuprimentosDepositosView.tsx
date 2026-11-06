import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBuilding,
  IconBuildingStore,
  IconBuildingWarehouse,
  IconEdit,
  IconMapPin,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSitemap,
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
import { Switch } from "@/components/ui/switch";
import {
  SuprimentosBootstrapResponse,
  SuprimentosDepot,
  fetchSuprimentosBootstrap,
  formatQty,
} from "../suprimentos_saldos/suprimentosApi";

export const FEATURE_META = {
  id: "suprimentos_depositos",
  appId: "suprimentos",
  slug: "depositos",
  aliases: ["stock_depots", "depositos-fisicos", "almoxarifados"],
  label: "Depósitos Físicos",
  icon: IconBuildingWarehouse,
  category: "addon" as const,
  order: 80,
  showInSidebar: false,
};

const LEVEL_LABELS: Record<number, { label: string; dot: string }> = {
  1: { label: "P1 — Central / Matriz", dot: "bg-sky-500" },
  2: { label: "P2 — Regional / Base", dot: "bg-amber-500" },
  3: { label: "P3 — Depósito Físico / Viatura", dot: "bg-emerald-500" },
};

export function SuprimentosDepositosView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [levelFilter, setLevelFilter] = useState<number>(0);

  const [modalOpen, setModalOpen] = useState(false);
  const [editingDepot, setEditingDepot] = useState<SuprimentosDepot | null>(null);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [positionLevel, setPositionLevel] = useState<number>(3);
  const [parentId, setParentId] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [responsiblePersonId, setResponsiblePersonId] = useState("");
  const [requesterPersonId, setRequesterPersonId] = useState("");
  const [ownerType, setOwnerType] = useState("warehouse");
  const [zipCode, setZipCode] = useState("");
  const [street, setStreet] = useState("");
  const [number, setNumber] = useState("");
  const [complement, setComplement] = useState("");
  const [neighborhood, setNeighborhood] = useState("");
  const [city, setCity] = useState("");
  const [stateUf, setStateUf] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [notes, setNotes] = useState("");
  const [cepLoading, setCepLoading] = useState(false);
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

  const depots = data?.depots || [];
  const departments = data?.departments || [];
  const persons = data?.persons || [];

  const filteredDepots = useMemo(() => {
    const q = search.trim().toLowerCase();
    return depots.filter((d) => {
      if (levelFilter > 0 && d.position_level !== levelFilter) return false;
      if (!q) return true;
      return (
        d.name.toLowerCase().includes(q) ||
        d.code.toLowerCase().includes(q) ||
        (d.parent_name || "").toLowerCase().includes(q) ||
        (d.responsible_person_name || "").toLowerCase().includes(q) ||
        (d.city || "").toLowerCase().includes(q)
      );
    });
  }, [depots, levelFilter, search]);

  const openModal = (depot?: SuprimentosDepot, presetLevel = 3, presetParentId = "") => {
    if (depot) {
      setEditingDepot(depot);
      setCode(depot.code);
      setName(depot.name);
      setPositionLevel(depot.position_level);
      setParentId(depot.parent_id || "");
      setDepartmentId(depot.department_id || "");
      setResponsiblePersonId(depot.responsible_person_id || "");
      setRequesterPersonId(depot.requester_person_id || "");
      setOwnerType(depot.owner_type || "warehouse");
      setZipCode(depot.zip_code || "");
      setStreet(depot.street || "");
      setNumber(depot.number || "");
      setComplement(depot.complement || "");
      setNeighborhood(depot.neighborhood || "");
      setCity(depot.city || "");
      setStateUf(depot.state || "");
      setIsActive(depot.is_active);
      setNotes(depot.notes || "");
    } else {
      setEditingDepot(null);
      setCode("");
      setName("");
      setPositionLevel(presetLevel);
      setParentId(presetParentId);
      setDepartmentId(departments[0]?.id || "");
      setResponsiblePersonId("");
      setRequesterPersonId("");
      setOwnerType("warehouse");
      setZipCode("");
      setStreet("");
      setNumber("");
      setComplement("");
      setNeighborhood("");
      setCity("");
      setStateUf("");
      setIsActive(true);
      setNotes("");
    }
    setModalOpen(true);
  };

  const handleLookupCep = async () => {
    const digits = zipCode.replace(/\D/g, "");
    if (digits.length !== 8) return;
    setCepLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get(`/api/v1/brasilapi/cep/${digits}`);
      const info = res.data;
      if (info) {
        setStreet(info.street || street);
        setNeighborhood(info.neighborhood || neighborhood);
        setCity(info.city || city);
        setStateUf(info.state || stateUf);
      }
    } finally {
      setCepLoading(false);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id || !name.trim()) return;
    setSaving(true);
    try {
      const payload = {
        code: code.trim() || null,
        name: name.trim(),
        position_level: positionLevel,
        parent_id: parentId || null,
        department_id: departmentId || null,
        responsible_person_id: responsiblePersonId || null,
        requester_person_id: requesterPersonId || null,
        owner_type: ownerType,
        zip_code: zipCode.trim() || null,
        street: street.trim() || null,
        number: number.trim() || null,
        complement: complement.trim() || null,
        neighborhood: neighborhood.trim() || null,
        city: city.trim() || null,
        state: stateUf.trim().toUpperCase() || null,
        is_active: isActive,
        notes: notes.trim() || null,
      };
      if (editingDepot) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/depots/${editingDepot.id}`,
          payload
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/depots`,
          payload
        );
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (d: SuprimentosDepot) => {
    if (!activeWorkspace?.id) return;
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/depots/${d.id}`
    );
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Depósitos Físicos"
        subtitle="Árvore P1 Central, P2 Regional e P3 Depósito Físico / Técnico."
        count={filteredDepots.length}
        countLabel="depósitos"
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
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => openModal(undefined, 1)}
            >
              <IconBuilding size={15} />
              <span>+ P1 Central</span>
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => openModal(undefined, 2)}
            >
              <IconSitemap size={15} />
              <span>+ P2 Regional</span>
            </Button>
            <Button type="button" size="sm" onClick={() => openModal(undefined, 3)}>
              <IconPlus size={15} />
              <span>+ P3 Depósito Físico</span>
            </Button>
          </div>
        }
      />

      <KpiGrid cols={4}>
        <KpiCard
          label="Total na Estrutura"
          value={depots.length}
          icon={<IconBuildingWarehouse size={18} />}
          variant="default"
        />
        <KpiCard
          label="Nível P1 (Central / Matriz)"
          value={depots.filter((d) => d.position_level === 1).length}
          icon={<IconBuilding size={18} />}
          variant="info"
        />
        <KpiCard
          label="Nível P2 (Regionais / Bases)"
          value={depots.filter((d) => d.position_level === 2).length}
          icon={<IconSitemap size={18} />}
          variant="default"
        />
        <KpiCard
          label="Nível P3 (Depósitos Físicos)"
          value={depots.filter((d) => d.position_level === 3).length}
          icon={<IconBuildingStore size={18} />}
          variant="success"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por código, nome do depósito, regional, responsável ou cidade..."
        onReset={() => {
          setSearch("");
          setLevelFilter(0);
        }}
      >
        <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
          {[
            { id: 0, label: "Todos os Níveis" },
            { id: 1, label: "P1 Central" },
            { id: 2, label: "P2 Regional" },
            { id: 3, label: "P3 Físico / Viatura" },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setLevelFilter(t.id)}
              className={`px-2.5 py-1 rounded font-medium transition-colors ${
                levelFilter === t.id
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
        {filteredDepots.length === 0 ? (
          <EmptyState
            icon={<IconBuildingWarehouse size={28} />}
            title="Nenhum depósito cadastrado"
            description="Estruture sua árvore P1 Central → P2 Regional → P3 Depósito Físico ou Viatura Técnica vinculada ao App Pessoas."
            action={
              <Button type="button" size="sm" onClick={() => openModal(undefined, 3)}>
                <IconPlus size={15} />
                <span>Cadastrar Primeiro Depósito</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-28">Código</th>
                  <th className="py-2.5 px-3">Nome / Hierarquia</th>
                  <th className="py-2.5 px-3 w-48">Nível</th>
                  <th className="py-2.5 px-3">Responsável / Solicitante (Pessoas)</th>
                  <th className="py-2.5 px-3">Localidade</th>
                  <th className="py-2.5 px-3 w-28 text-right">Saldo Físico</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredDepots.map((d) => {
                  const lvl = LEVEL_LABELS[d.position_level] || LEVEL_LABELS[3];
                  return (
                    <tr key={d.id} className="hover:bg-muted/30 transition-colors">
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openModal(d)}
                          >
                            Editar Depósito
                          </ActionMenuItem>
                          {d.position_level < 3 && (
                            <ActionMenuItem
                              icon={<IconPlus size={14} />}
                              onClick={() => openModal(undefined, d.position_level + 1, d.id)}
                            >
                              Adicionar Sub-Nível (P{d.position_level + 1})
                            </ActionMenuItem>
                          )}
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => handleDelete(d)}
                          >
                            Excluir Depósito
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 font-mono font-semibold">{d.code}</td>
                      <td className="py-2 px-3">
                        <div className="font-medium text-foreground">{d.name}</div>
                        {d.parent_name && (
                          <div className="text-[11px] text-muted-foreground">
                            Vinculado a: {d.parent_name}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-3">
                        <span className="inline-flex items-center gap-1.5 font-medium">
                          <span className={`h-2 w-2 rounded-full ${lvl.dot}`} />
                          {lvl.label}
                        </span>
                      </td>
                      <td className="py-2 px-3 text-muted-foreground">
                        <div>Resp.: {d.responsible_person_name || "—"}</div>
                        {d.requester_person_name && (
                          <div className="text-[10px]">Solic.: {d.requester_person_name}</div>
                        )}
                      </td>
                      <td className="py-2 px-3 text-muted-foreground">
                        {d.city ? `${d.city}/${d.state || ""}` : "—"}
                      </td>
                      <td className="py-2 px-3 text-right font-mono font-bold">
                        {formatQty(d.total_balance_qty)}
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
            className="w-full max-w-2xl rounded-xl border border-border bg-card text-card-foreground shadow-xl overflow-hidden"
          >
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <h3 className="text-sm font-bold">
                {editingDepot ? "Editar Depósito" : "Novo Depósito na Árvore WMS"}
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

            <div className="p-5 space-y-4 max-h-[75vh] overflow-y-auto text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Nível Hierárquico</label>
                  <SearchableSelect
                    value={String(positionLevel)}
                    onChange={(v) => setPositionLevel(Number(v || 3))}
                    options={[
                      { value: "1", label: "P1 — Central / Matriz" },
                      { value: "2", label: "P2 — Regional / Base" },
                      { value: "3", label: "P3 — Depósito Físico / Técnico" },
                    ]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Código</label>
                  <ClearableInput
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    onClear={() => setCode("")}
                    placeholder="Auto (ex.: DEP-01)"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Depósito Superior (Pai)</label>
                  <SearchableSelect
                    value={parentId}
                    onChange={setParentId}
                    options={[
                      { value: "", label: "— Raiz / Nenhum —" },
                      ...depots
                        .filter((d) => d.id !== editingDepot?.id)
                        .map((d) => ({
                          value: d.id,
                          label: `[P${d.position_level}] ${d.code} — ${d.name}`,
                        })),
                    ]}
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Nome do Depósito / Almoxarifado *</label>
                <ClearableInput
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Ex.: Almoxarifado Central Contagem ou Viatura Equipe 01"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Responsável (App Pessoas)</label>
                  <SearchableSelect
                    value={responsiblePersonId}
                    onChange={setResponsiblePersonId}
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
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Solicitante / Contrato</label>
                  <SearchableSelect
                    value={requesterPersonId}
                    onChange={setRequesterPersonId}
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
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Departamento / Setor</label>
                  <SearchableSelect
                    value={departmentId}
                    onChange={setDepartmentId}
                    options={[
                      { value: "", label: "— Nenhum —" },
                      ...departments.map((d) => ({ value: d.id, label: d.name })),
                    ]}
                  />
                </div>
              </div>

              {/* Endereço Físico com BrasilAPI CEP */}
              <div className="pt-2 border-t border-border space-y-3">
                <div className="font-bold flex items-center gap-1.5">
                  <IconMapPin size={14} className="text-primary" />
                  <span>Endereço Físico (Consulta Automática BrasilAPI)</span>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-2.5 items-end">
                  <div className="sm:col-span-4">
                    <label className="text-xs font-normal text-muted-foreground block mb-1">CEP</label>
                    <div className="flex gap-1.5">
                      <MaskedInput
                        mask="cep"
                        value={zipCode}
                        onChange={(e) => setZipCode(e.target.value)}
                        placeholder="00000-000"
                      />
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={handleLookupCep}
                        disabled={cepLoading}
                        title="Consultar CEP via BrasilAPI"
                      >
                        <IconSearch size={14} />
                      </Button>
                    </div>
                  </div>
                  <div className="sm:col-span-6">
                    <label className="text-xs font-normal text-muted-foreground block mb-1">Logradouro / Rua</label>
                    <ClearableInput
                      value={street}
                      onChange={(e) => setStreet(e.target.value)}
                      onClear={() => setStreet("")}
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label className="text-xs font-normal text-muted-foreground block mb-1">Número</label>
                    <ClearableInput
                      value={number}
                      onChange={(e) => setNumber(e.target.value)}
                      onClear={() => setNumber("")}
                    />
                  </div>
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  <div>
                    <label className="text-xs font-normal text-muted-foreground block mb-1">Bairro</label>
                    <ClearableInput
                      value={neighborhood}
                      onChange={(e) => setNeighborhood(e.target.value)}
                      onClear={() => setNeighborhood("")}
                    />
                  </div>
                  <div>
                    <label className="text-xs font-normal text-muted-foreground block mb-1">Cidade</label>
                    <ClearableInput
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      onClear={() => setCity("")}
                    />
                  </div>
                  <div>
                    <label className="text-xs font-normal text-muted-foreground block mb-1">UF</label>
                    <ClearableInput
                      value={stateUf}
                      onChange={(e) => setStateUf(e.target.value)}
                      onClear={() => setStateUf("")}
                      maxLength={2}
                    />
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between rounded-lg border border-border p-2.5">
                <span className="font-semibold">Depósito Ativo</span>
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
                {saving ? "Salvando..." : "Salvar Depósito"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export default SuprimentosDepositosView;
