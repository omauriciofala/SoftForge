import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBuilding,
  IconBuildingStore,
  IconBuildingWarehouse,
  IconChevronDown,
  IconChevronRight,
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

export { FEATURE_META } from "./meta";

const LEVEL_LABELS: Record<number, { label: string; dot: string }> = {
  1: { label: "P1 - Solicitante", dot: "bg-sky-500" },
  2: { label: "P2 - Regional", dot: "bg-amber-500" },
  3: { label: "P3 - Local Físico", dot: "bg-emerald-500" },
};

export function SuprimentosDepositosView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [levelFilter, setLevelFilter] = useState<number>(0);
  const [collapsedIds, setCollapsedIds] = useState<Set<string>>(new Set());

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
  const [reference, setReference] = useState("");
  const [gpsLat, setGpsLat] = useState("");
  const [gpsLng, setGpsLng] = useState("");
  const [ibgeCode, setIbgeCode] = useState("");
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

  const toggleCollapse = useCallback((depotId: string) => {
    setCollapsedIds((prev) => {
      const next = new Set(prev);
      if (next.has(depotId)) next.delete(depotId);
      else next.add(depotId);
      return next;
    });
  }, []);

  const parentDepotIds = useMemo(() => {
    const ids = new Set<string>();
    for (const d of depots) {
      if (d.parent_id) ids.add(d.parent_id);
    }
    return ids;
  }, [depots]);

  const expandAll = useCallback(() => setCollapsedIds(new Set()), []);
  const collapseAll = useCallback(() => setCollapsedIds(new Set(parentDepotIds)), [parentDepotIds]);

  const treeRows = useMemo(() => {
    const q = search.trim().toLowerCase();
    const matchesSearch = (d: SuprimentosDepot) =>
      !q ||
      d.name.toLowerCase().includes(q) ||
      d.code.toLowerCase().includes(q) ||
      (d.parent_name || "").toLowerCase().includes(q) ||
      (d.responsible_person_name || "").toLowerCase().includes(q) ||
      (d.city || "").toLowerCase().includes(q);

    const byId = new Map<string, SuprimentosDepot>();
    const childrenByParent = new Map<string, SuprimentosDepot[]>();
    for (const d of depots) {
      byId.set(d.id, d);
    }
    for (const d of depots) {
      const pid = d.parent_id && byId.has(d.parent_id) ? d.parent_id : "";
      const list = childrenByParent.get(pid) || [];
      list.push(d);
      childrenByParent.set(pid, list);
    }
    for (const list of childrenByParent.values()) {
      list.sort(
        (a, b) =>
          a.position_level - b.position_level ||
          a.code.localeCompare(b.code) ||
          a.name.localeCompare(b.name)
      );
    }

    const totalBalanceById = new Map<string, number>();
    const computeTotalBalance = (id: string): number => {
      if (totalBalanceById.has(id)) return totalBalanceById.get(id)!;
      const node = byId.get(id);
      let sum = Number(node?.total_balance_qty || 0);
      for (const child of childrenByParent.get(id) || []) {
        sum += computeTotalBalance(child.id);
      }
      totalBalanceById.set(id, sum);
      return sum;
    };
    for (const d of depots) computeTotalBalance(d.id);

    if (levelFilter > 0) {
      return depots
        .filter((d) => d.position_level === levelFilter && matchesSearch(d))
        .map((depot) => ({
          depot,
          depth: 0,
          hasChildren: (childrenByParent.get(depot.id) || []).length > 0,
          childrenCount: (childrenByParent.get(depot.id) || []).length,
          isExpanded: true,
          isLastChild: false,
          ancestorContinuations: [] as boolean[],
          totalBalanceQty: totalBalanceById.get(depot.id) ?? depot.total_balance_qty,
          showParentHint: Boolean(depot.parent_name),
        }));
    }

    const visibleIds = new Set<string>();
    if (q) {
      for (const d of depots) {
        if (matchesSearch(d)) {
          let curr: SuprimentosDepot | undefined = d;
          while (curr) {
            visibleIds.add(curr.id);
            curr = curr.parent_id ? byId.get(curr.parent_id) : undefined;
          }
        }
      }
    }

    const rows: {
      depot: SuprimentosDepot;
      depth: number;
      hasChildren: boolean;
      childrenCount: number;
      isExpanded: boolean;
      isLastChild: boolean;
      ancestorContinuations: boolean[];
      totalBalanceQty: number;
      showParentHint: boolean;
    }[] = [];

    const roots = (childrenByParent.get("") || []).filter((d) => !q || visibleIds.has(d.id));

    const visit = (
      node: SuprimentosDepot,
      depth: number,
      isLastChild: boolean,
      ancestorContinuations: boolean[]
    ) => {
      const allChildren = childrenByParent.get(node.id) || [];
      const visibleChildren = allChildren.filter((c) => !q || visibleIds.has(c.id));
      const hasChildren = allChildren.length > 0;
      const isExpanded = q ? true : !collapsedIds.has(node.id);

      rows.push({
        depot: node,
        depth,
        hasChildren,
        childrenCount: allChildren.length,
        isExpanded,
        isLastChild,
        ancestorContinuations,
        totalBalanceQty: totalBalanceById.get(node.id) ?? node.total_balance_qty,
        showParentHint: false,
      });

      if (hasChildren && isExpanded) {
        visibleChildren.forEach((child, idx) => {
          const childIsLast = idx === visibleChildren.length - 1;
          visit(
            child,
            depth + 1,
            childIsLast,
            depth === 0 ? [] : [...ancestorContinuations, !isLastChild]
          );
        });
      }
    };

    roots.forEach((root, idx) => {
      visit(root, 0, idx === roots.length - 1, []);
    });

    return rows;
  }, [depots, levelFilter, search, collapsedIds]);

  const resolveInheritedRequesterId = useCallback(
    (targetParentId: string): string => {
      let currId: string | null | undefined = targetParentId;
      const visited = new Set<string>();
      while (currId && !visited.has(currId)) {
        visited.add(currId);
        const found = depots.find((d) => d.id === currId);
        if (!found) break;
        if (found.requester_person_id) return found.requester_person_id;
        currId = found.parent_id;
      }
      return "";
    },
    [depots]
  );

  const openModal = (depot?: SuprimentosDepot, presetLevel = 3, presetParentId = "") => {
    if (depot) {
      setEditingDepot(depot);
      setCode(depot.code);
      setName(depot.name);
      setPositionLevel(depot.position_level);
      setParentId(depot.parent_id || "");
      setDepartmentId(depot.department_id || "");
      setResponsiblePersonId(depot.responsible_person_id || "");
      setRequesterPersonId(
        depot.requester_person_id ||
          (depot.parent_id ? resolveInheritedRequesterId(depot.parent_id) : "")
      );
      setOwnerType(depot.owner_type || "warehouse");
      setZipCode(depot.zip_code || "");
      setStreet(depot.street || "");
      setNumber(depot.number || "");
      setComplement(depot.complement || "");
      setNeighborhood(depot.neighborhood || "");
      setCity(depot.city || "");
      setStateUf(depot.state || "");
      setReference(depot.reference || "");
      setGpsLat(depot.gps_lat || "");
      setGpsLng(depot.gps_lng || "");
      setIbgeCode(depot.ibge_code || "");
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
      setRequesterPersonId(
        presetParentId ? resolveInheritedRequesterId(presetParentId) : ""
      );
      setOwnerType("warehouse");
      setZipCode("");
      setStreet("");
      setNumber("");
      setComplement("");
      setNeighborhood("");
      setCity("");
      setStateUf("");
      setReference("");
      setGpsLat("");
      setGpsLng("");
      setIbgeCode("");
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
        code: positionLevel === 3 ? code.trim() || null : null,
        name: name.trim(),
        position_level: positionLevel,
        parent_id: positionLevel === 1 ? null : parentId || null,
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
        reference: reference.trim() || null,
        gps_lat: gpsLat.trim() || null,
        gps_lng: gpsLng.trim() || null,
        ibge_code: ibgeCode.trim() || null,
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
        subtitle="P1 - Solicitante, P2 - Regional e P3 - Local Físico."
        count={treeRows.length}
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
              <span>+ P1 - Solicitante</span>
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => openModal(undefined, 2)}
            >
              <IconSitemap size={15} />
              <span>+ P2 - Regional</span>
            </Button>
            <Button type="button" size="sm" onClick={() => openModal(undefined, 3)}>
              <IconPlus size={15} />
              <span>+ P3 - Local Físico</span>
            </Button>
          </div>
        }
      />

      <KpiGrid cols={4}>
        <KpiCard
          label="Total"
          value={depots.length}
          icon={<IconBuildingWarehouse size={18} />}
          variant="default"
        />
        <KpiCard
          label="P1 - Solicitante"
          value={depots.filter((d) => d.position_level === 1).length}
          icon={<IconBuilding size={18} />}
          variant="info"
        />
        <KpiCard
          label="P2 - Regional"
          value={depots.filter((d) => d.position_level === 2).length}
          icon={<IconSitemap size={18} />}
          variant="default"
        />
        <KpiCard
          label="P3 - Local Físico"
          value={depots.filter((d) => d.position_level === 3).length}
          icon={<IconBuildingStore size={18} />}
          variant="success"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por código, nome, regional ou cidade..."
        onReset={() => {
          setSearch("");
          setLevelFilter(0);
        }}
      >
        <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
          {[
            { id: 0, label: "Todos" },
            { id: 1, label: "P1 - Solicitante" },
            { id: 2, label: "P2 - Regional" },
            { id: 3, label: "P3 - Local Físico" },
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
        {levelFilter === 0 && parentDepotIds.size > 0 && (
          <div className="inline-flex items-center gap-1 text-xs">
            <button
              type="button"
              onClick={expandAll}
              disabled={collapsedIds.size === 0}
              className="px-2 py-1 rounded border border-border bg-background text-muted-foreground hover:text-foreground disabled:opacity-40 transition-colors"
            >
              Expandir
            </button>
            <button
              type="button"
              onClick={collapseAll}
              disabled={collapsedIds.size >= parentDepotIds.size}
              className="px-2 py-1 rounded border border-border bg-background text-muted-foreground hover:text-foreground disabled:opacity-40 transition-colors"
            >
              Recolher
            </button>
          </div>
        )}
      </ListingFilters>

      <DataTableCard>
        {treeRows.length === 0 ? (
          <EmptyState
            icon={<IconBuildingWarehouse size={28} />}
            title="Nenhum depósito cadastrado"
            description="Cadastre depósitos nos níveis P1 - Solicitante, P2 - Regional e P3 - Local Físico."
            action={
              <Button type="button" size="sm" onClick={() => openModal(undefined, 3)}>
                <IconPlus size={15} />
                <span>Novo Depósito</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3">Nome</th>
                  <th className="py-2.5 px-3 w-36">Código</th>
                  <th className="py-2.5 px-3 w-44">Nível</th>
                  <th className="py-2.5 px-3">Solicitante / Responsável</th>
                  <th className="py-2.5 px-3">Cidade</th>
                  <th className="py-2.5 px-3 w-28 text-right">Saldo</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {treeRows.map((row) => {
                  const d = row.depot;
                  const lvl = LEVEL_LABELS[d.position_level] || LEVEL_LABELS[3];
                  const LevelIcon =
                    d.position_level === 1
                      ? IconBuilding
                      : d.position_level === 2
                        ? IconSitemap
                        : IconBuildingStore;
                  const iconColor =
                    d.position_level === 1
                      ? "text-sky-600"
                      : d.position_level === 2
                        ? "text-amber-600"
                        : "text-emerald-600";
                  const nameWeight =
                    d.position_level === 1
                      ? "font-semibold text-foreground"
                      : d.position_level === 2
                        ? "font-medium text-foreground"
                        : "font-normal text-foreground";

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
                      <td className="py-2 px-3">
                        <div className="flex items-center gap-1">
                          {row.ancestorContinuations.map((hasLine, idx) => (
                            <span
                              key={idx}
                              className="inline-flex w-5 justify-center font-mono text-muted-foreground/60 select-none shrink-0"
                            >
                              {hasLine ? "│" : " "}
                            </span>
                          ))}
                          {row.depth > 0 && (
                            <span className="inline-flex w-5 justify-center font-mono text-muted-foreground/70 select-none shrink-0">
                              {row.isLastChild ? "└─" : "├─"}
                            </span>
                          )}
                          {row.hasChildren && levelFilter === 0 ? (
                            <button
                              type="button"
                              onClick={() => toggleCollapse(d.id)}
                              aria-label={row.isExpanded ? "Recolher" : "Expandir"}
                              className="inline-flex h-5 w-5 items-center justify-center rounded hover:bg-muted text-muted-foreground hover:text-foreground transition-colors shrink-0"
                            >
                              {row.isExpanded ? (
                                <IconChevronDown size={14} />
                              ) : (
                                <IconChevronRight size={14} />
                              )}
                            </button>
                          ) : row.depth === 0 && levelFilter === 0 ? (
                            <span className="inline-block w-5 shrink-0" />
                          ) : null}
                          <LevelIcon size={14} className={`${iconColor} shrink-0`} />
                          <span className={nameWeight}>{d.name}</span>
                          {row.hasChildren && (
                            <span className="ml-1 text-[11px] text-muted-foreground">
                              ({row.childrenCount})
                            </span>
                          )}
                        </div>
                        {row.showParentHint && d.parent_name && (
                          <div className="text-[11px] text-muted-foreground pl-5">
                            Vinculado a: {d.parent_name}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-3 font-mono font-semibold text-muted-foreground">
                        {d.position_level === 3 && d.code ? d.code : "—"}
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
                        {formatQty(row.totalBalanceQty)}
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
                {editingDepot ? "Editar Depósito" : "Novo Depósito"}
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
              <div
                className={`grid grid-cols-1 ${
                  positionLevel === 3 ? "sm:grid-cols-3" : "sm:grid-cols-2"
                } gap-3`}
              >
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Nível</label>
                  <SearchableSelect
                    value={String(positionLevel)}
                    onChange={(v) => {
                      const nextLvl = Number(v || 3);
                      setPositionLevel(nextLvl);
                      if (nextLvl < 3) {
                        setCode("");
                      }
                      if (nextLvl === 1) {
                        setParentId("");
                      }
                    }}
                    options={[
                      { value: "1", label: "P1 - Solicitante" },
                      { value: "2", label: "P2 - Regional" },
                      { value: "3", label: "P3 - Local Físico" },
                    ]}
                  />
                </div>
                {positionLevel === 3 && (
                  <div>
                    <label className="text-xs font-normal text-muted-foreground block mb-1">Código</label>
                    <ClearableInput
                      value={code}
                      onChange={(e) => setCode(e.target.value)}
                      onClear={() => setCode("")}
                      placeholder="Ex.: DEP-01"
                    />
                  </div>
                )}
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Depósito Superior</label>
                  <SearchableSelect
                    value={positionLevel === 1 ? "" : parentId}
                    onChange={(nextParentId) => {
                      setParentId(nextParentId);
                      if (nextParentId) {
                        const inheritedReq = resolveInheritedRequesterId(nextParentId);
                        if (inheritedReq) {
                          setRequesterPersonId(inheritedReq);
                        }
                      }
                    }}
                    options={
                      positionLevel === 1
                        ? [{ value: "", label: "— Raiz (P1 - Solicitante) —" }]
                        : [
                            { value: "", label: "— Nenhum —" },
                            ...depots
                              .filter(
                                (d) =>
                                  d.id !== editingDepot?.id &&
                                  (positionLevel === 2
                                    ? d.position_level === 1
                                    : d.position_level < 3)
                              )
                              .map((d) => ({
                                value: d.id,
                                label: `[P${d.position_level}] ${d.name}`,
                              })),
                          ]
                    }
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">Nome *</label>
                <ClearableInput
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Ex.: Belém - B2B"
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
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">Referência</label>
                  <ClearableInput
                    value={reference}
                    onChange={(e) => setReference(e.target.value)}
                    onClear={() => setReference("")}
                    maxLength={160}
                    placeholder="Ponto de referência próximo ao depósito..."
                  />
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                  <div>
                    <label className="text-xs font-normal text-muted-foreground block mb-1">Latitude GPS</label>
                    <ClearableInput
                      value={gpsLat}
                      onChange={(e) => setGpsLat(e.target.value)}
                      onClear={() => setGpsLat("")}
                      maxLength={32}
                      placeholder="Ex.: -1.4558"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-normal text-muted-foreground block mb-1">Longitude GPS</label>
                    <ClearableInput
                      value={gpsLng}
                      onChange={(e) => setGpsLng(e.target.value)}
                      onClear={() => setGpsLng("")}
                      maxLength={32}
                      placeholder="Ex.: -48.4902"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-normal text-muted-foreground block mb-1">Código IBGE</label>
                    <ClearableInput
                      value={ibgeCode}
                      onChange={(e) => setIbgeCode(e.target.value)}
                      onClear={() => setIbgeCode("")}
                      maxLength={20}
                      placeholder="Ex.: 1501402"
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
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

export default SuprimentosDepositosView;
