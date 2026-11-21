import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBan,
  IconBarcode,
  IconCheck,
  IconEdit,
  IconPackages,
  IconPlus,
  IconRefresh,
  IconStar,
  IconStarFilled,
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
import { Switch } from "@/components/ui/switch";
import { EntityAttachments } from "@/features/storage/EntityAttachments";
import {
  SuprimentosBootstrapResponse,
  SuprimentosMaterial,
  SuprimentosRequesterCode,
  fetchSuprimentosBootstrap,
  formatCurrencyBRL,
  formatQty,
} from "../suprimentos_saldos/suprimentosApi";

export { FEATURE_META } from "./meta";

export function SuprimentosMateriaisView() {
  const { activeWorkspace } = useWorkspaces();

  const [data, setData] = useState<SuprimentosBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [search, setSearch] = useState("");
  const [tabFilter, setTabFilter] = useState<"all" | "serial" | "no_serial" | "blocked">("all");
  const [selectedRequesterId, setSelectedRequesterId] = useState<string>("");
  const autoSelectedRequesterRef = React.useRef(false);

  // Modal de cadastro/edição
  const [modalOpen, setModalOpen] = useState(false);
  const [editingMat, setEditingMat] = useState<SuprimentosMaterial | null>(null);
  const [code, setCode] = useState("");
  const [codeOwn, setCodeOwn] = useState("");
  const [name, setName] = useState("");
  const [shortName, setShortName] = useState("");
  const [unitId, setUnitId] = useState("");
  const [departmentId, setDepartmentId] = useState("");
  const [hasSerial, setHasSerial] = useState(false);
  const [hasBatch, setHasBatch] = useState(false);
  const [appControl, setAppControl] = useState(true);
  const [isBlocked, setIsBlocked] = useState(false);
  const [minStock, setMinStock] = useState("0");
  const [unitCost, setUnitCost] = useState("0");
  const [requesterCodes, setRequesterCodes] = useState<SuprimentosRequesterCode[]>([]);
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    if (!activeWorkspace?.id) return;
    setLoading(true);
    try {
      const res = await fetchSuprimentosBootstrap(activeWorkspace.id);
      if (!autoSelectedRequesterRef.current) {
        const requesterIdsWithDepot = new Set(
          (res.depots || [])
            .filter((d) => d.is_active !== false && d.requester_person_id)
            .map((d) => String(d.requester_person_id))
        );
        const matchingRequesters = (res.persons || []).filter((p) =>
          requesterIdsWithDepot.has(String(p.id))
        );
        if (matchingRequesters.length === 1) {
          autoSelectedRequesterRef.current = true;
          setSelectedRequesterId(matchingRequesters[0].id);
        }
      }
      setData(res);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace?.id]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const materials = data?.materials || [];
  const units = data?.units || [];
  const departments = data?.departments || [];
  const depots = data?.depots || [];
  const persons = data?.persons || [];

  // Solicitantes que possuem ao menos um depósito ativo vinculado
  const requestersWithDepots = useMemo(() => {
    const requesterIdsWithDepot = new Set(
      depots
        .filter((d) => d.is_active !== false && d.requester_person_id)
        .map((d) => String(d.requester_person_id))
    );
    return persons.filter((p) => requesterIdsWithDepot.has(String(p.id)));
  }, [persons, depots]);

  // Caso haja apenas 1 solicitante com depósito, ele já vem pré-selecionado automaticamente
  useEffect(() => {
    if (requestersWithDepots.length === 1 && !autoSelectedRequesterRef.current) {
      autoSelectedRequesterRef.current = true;
      setSelectedRequesterId(requestersWithDepots[0].id);
    }
  }, [requestersWithDepots]);

  const selectedRequester = useMemo(
    () => requestersWithDepots.find((r) => r.id === selectedRequesterId) || null,
    [requestersWithDepots, selectedRequesterId]
  );

  const getMaterialRequesterCodes = useCallback(
    (mat: SuprimentosMaterial): SuprimentosRequesterCode[] => {
      if (!selectedRequester) return [];
      const reqNameLower = selectedRequester.name.trim().toLowerCase();
      return (mat.requester_codes || []).filter((rc) => {
        if (!rc.code || !rc.code.trim()) return false;
        if (rc.requester_person_id && rc.requester_person_id === selectedRequester.id) {
          return true;
        }
        return (rc.requester_name || "").trim().toLowerCase() === reqNameLower;
      });
    },
    [selectedRequester]
  );

  const filteredMaterials = useMemo(() => {
    const q = search.trim().toLowerCase();
    return materials.filter((m) => {
      if (tabFilter === "serial" && !m.has_serial_number) return false;
      if (tabFilter === "no_serial" && m.has_serial_number) return false;
      if (tabFilter === "blocked" && !m.is_blocked) return false;
      if (!q) return true;
      const relevantCodes = selectedRequester
        ? getMaterialRequesterCodes(m)
        : m.requester_codes || [];
      const reqMatch = relevantCodes.some(
        (rc) =>
          (rc.code || "").toLowerCase().includes(q) ||
          (rc.requester_name || "").toLowerCase().includes(q)
      );
      return (
        m.name.toLowerCase().includes(q) ||
        m.code.toLowerCase().includes(q) ||
        (m.code_own || "").toLowerCase().includes(q) ||
        (m.short_name || "").toLowerCase().includes(q) ||
        (m.legacy_name || "").toLowerCase().includes(q) ||
        (m.department_name || "").toLowerCase().includes(q) ||
        reqMatch
      );
    });
  }, [materials, tabFilter, search, selectedRequester, getMaterialRequesterCodes]);

  const getRequesterCodeKey = useCallback(
    (rc: SuprimentosRequesterCode): string => {
      if (rc.requester_person_id) {
        return `id:${rc.requester_person_id}`;
      }
      const nameLower = (rc.requester_name || "").trim().toLowerCase();
      if (nameLower) {
        const matched = persons.find((p) => p.name.trim().toLowerCase() === nameLower);
        if (matched) return `id:${matched.id}`;
        return `name:${nameLower}`;
      }
      return "";
    },
    [persons]
  );

  const promoteRequesterCodeToPrimary = useCallback(
    (idx: number) => {
      setRequesterCodes((prev) => {
        if (idx <= 0 || idx >= prev.length) return prev;
        const target = prev[idx];
        const targetKey = getRequesterCodeKey(target);
        const firstIdx = targetKey
          ? prev.findIndex((item) => getRequesterCodeKey(item) === targetKey)
          : 0;
        const insertAt = firstIdx >= 0 && firstIdx < idx ? firstIdx : 0;
        if (insertAt === idx) return prev;
        const withoutTarget = prev.filter((_, i) => i !== idx);
        const next = [...withoutTarget];
        next.splice(insertAt, 0, target);
        return next;
      });
    },
    [getRequesterCodeKey]
  );

  const openModal = (mat?: SuprimentosMaterial) => {
    if (mat) {
      setEditingMat(mat);
      setCode(mat.code);
      setCodeOwn(mat.code_own || "");
      setName(mat.name);
      setShortName(mat.short_name || "");
      setUnitId(mat.unit_id || "");
      setDepartmentId(mat.department_id || "");
      setHasSerial(mat.has_serial_number);
      setHasBatch(mat.has_batch_number);
      setAppControl(mat.app_control_enabled);
      setIsBlocked(mat.is_blocked);
      setMinStock(String(mat.min_stock || 0));
      setUnitCost(String(mat.unit_cost || 0));
      const normalizedCodes = (mat.requester_codes || []).map((rc) => {
        if (rc.requester_person_id) return rc;
        const nameLower = (rc.requester_name || "").trim().toLowerCase();
        const matchedPerson = nameLower
          ? persons.find((p) => p.name.trim().toLowerCase() === nameLower)
          : undefined;
        return matchedPerson
          ? {
              ...rc,
              requester_person_id: matchedPerson.id,
              requester_name: matchedPerson.name,
            }
          : rc;
      });
      setRequesterCodes(normalizedCodes);
      setNotes(mat.notes || "");
    } else {
      setEditingMat(null);
      setCode("");
      setCodeOwn("");
      setName("");
      setShortName("");
      setUnitId(units[0]?.id || "");
      setDepartmentId(departments[0]?.id || "");
      setHasSerial(false);
      setHasBatch(false);
      setAppControl(true);
      setIsBlocked(false);
      setMinStock("0");
      setUnitCost("0");
      setRequesterCodes([]);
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
        code_own: codeOwn.trim() || null,
        name: name.trim(),
        short_name: shortName.trim() || null,
        unit_id: unitId || null,
        department_id: departmentId || null,
        has_serial_number: hasSerial,
        has_batch_number: hasBatch,
        app_control_enabled: appControl,
        is_blocked: isBlocked,
        min_stock: Number(minStock || 0),
        unit_cost: Number(unitCost || 0),
        requester_codes: requesterCodes.filter((rc) => rc.code.trim()),
        notes: notes.trim() || null,
      };
      if (editingMat) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/materials/${editingMat.id}`,
          payload
        );
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/materials`,
          payload
        );
      }
      setModalOpen(false);
      await loadData();
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (mat: SuprimentosMaterial) => {
    if (!activeWorkspace?.id) return;
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${activeWorkspace.id}/suprimentos/materials/${mat.id}`
    );
    await loadData();
  };

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Catálogo de Materiais"
        subtitle="Cadastro de SKUs, especificações, controle serial e códigos."
        count={filteredMaterials.length}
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
            <Button type="button" size="sm" onClick={() => openModal()}>
              <IconPlus size={15} />
              <span>Novo Material</span>
            </Button>
          </div>
        }
      />

      <KpiGrid cols={4}>
        <KpiCard
          label="Total no Catálogo"
          value={materials.length}
          icon={<IconPackages size={18} />}
          variant="default"
        />
        <KpiCard
          label="Controlam Nº de Série"
          value={materials.filter((m) => m.has_serial_number).length}
          icon={<IconBarcode size={18} />}
          variant="info"
        />
        <KpiCard
          label="Ativos no App Campo"
          value={materials.filter((m) => m.app_control_enabled && !m.is_blocked).length}
          icon={<IconCheck size={18} />}
          variant="success"
        />
        <KpiCard
          label="Bloqueados / Inativos"
          value={materials.filter((m) => m.is_blocked).length}
          icon={<IconBan size={18} />}
          variant="danger"
        />
      </KpiGrid>

      <ListingFilters
        search={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por código SKU, descrição, nome curto ou setor..."
        onReset={() => {
          setSearch("");
          setTabFilter("all");
          if (requestersWithDepots.length === 1) {
            setSelectedRequesterId(requestersWithDepots[0].id);
          } else {
            setSelectedRequesterId("");
          }
        }}
      >
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-md border border-border bg-muted/30 p-0.5 text-xs">
            {[
              { id: "all", label: "Todos" },
              { id: "serial", label: "Serializados" },
              { id: "no_serial", label: "Não Serializados" },
              { id: "blocked", label: "Bloqueados" },
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() =>
                  setTabFilter(t.id as "all" | "serial" | "no_serial" | "blocked")
                }
                className={`px-2.5 py-1 rounded font-medium transition-colors ${
                  tabFilter === t.id
                    ? "bg-background text-primary shadow-2xs"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {t.label}
              </button>
            ))}
          </div>

          {requestersWithDepots.length > 0 && (
            <select
              value={selectedRequesterId}
              onChange={(e) => setSelectedRequesterId(e.target.value)}
              aria-label="Filtrar por Solicitante"
              className="h-8 rounded-md border border-border bg-background px-2.5 text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-ring"
            >
              <option value="">-- Sem solicitante --</option>
              {requestersWithDepots.map((req) => (
                <option key={req.id} value={req.id}>
                  Solicitante: {req.name}
                </option>
              ))}
            </select>
          )}
        </div>
      </ListingFilters>

      <DataTableCard>
        {filteredMaterials.length === 0 ? (
          <EmptyState
            icon={<IconPackages size={28} />}
            title="Nenhum material cadastrado"
            description="Cadastre os SKUs, equipamentos serializados e insumos do seu almoxarifado."
            action={
              <Button type="button" size="sm" onClick={() => openModal()}>
                <IconPlus size={15} />
                <span>Cadastrar Primeiro Material</span>
              </Button>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                <tr>
                  <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                  <th className="py-2.5 px-3 w-32">Código SKU</th>
                  {selectedRequester && (
                    <th className="py-2.5 px-3 w-40">Cód. Solicitante</th>
                  )}
                  <th className="py-2.5 px-3">Descrição do Material</th>
                  <th className="py-2.5 px-3 w-44">Departamento</th>
                  <th className="py-2.5 px-3 w-16 text-center">UN</th>
                  <th className="py-2.5 px-3 w-28 text-center">Controle</th>
                  <th className="py-2.5 px-3 w-28 text-right">Custo Unit.</th>
                  <th className="py-2.5 px-3 w-28 text-right">Saldo Atual</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {filteredMaterials.map((mat) => {
                  const reqCodes = getMaterialRequesterCodes(mat);
                  return (
                    <tr key={mat.id} className="transition-colors">
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openModal(mat)}
                          >
                            Editar Material
                          </ActionMenuItem>
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => handleDelete(mat)}
                          >
                            Excluir Material
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 font-mono font-semibold">
                        <div>{mat.code}</div>
                        {mat.code_own && mat.code_own !== mat.code && (
                          <div className="text-[10px] text-muted-foreground">
                            Próprio: {mat.code_own}
                          </div>
                        )}
                      </td>
                      {selectedRequester && (
                        <td className="py-2 px-3 font-mono text-xs">
                          {reqCodes.length > 0 ? (
                            <div>
                              <div className="font-semibold text-foreground">
                                {reqCodes[0].code}
                              </div>
                              <div className="text-[10px] text-muted-foreground truncate max-w-[140px]">
                                {selectedRequester.name}
                              </div>
                            </div>
                          ) : (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </td>
                      )}
                    <td className="py-2 px-3">
                      <div className="font-medium text-foreground">{mat.name}</div>
                      {mat.short_name && (
                        <div className="text-[11px] text-muted-foreground">{mat.short_name}</div>
                      )}
                    </td>
                    <td className="py-2 px-3 text-muted-foreground">
                      {mat.department_name || "—"}
                    </td>
                    <td className="py-2 px-3 text-center font-mono">{mat.unit_symbol}</td>
                    <td className="py-2 px-3 text-center">
                      <span className="inline-flex items-center gap-1.5">
                        <span
                          className={`h-2 w-2 rounded-full ${
                            mat.is_blocked
                              ? "bg-destructive"
                              : mat.has_serial_number
                                ? "bg-sky-500"
                                : "bg-emerald-500"
                          }`}
                        />
                        {mat.is_blocked
                          ? "Bloqueado"
                          : mat.has_serial_number
                            ? "Serializado"
                            : "Quantidade"}
                      </span>
                    </td>
                    <td className="py-2 px-3 text-right font-mono">
                      {formatCurrencyBRL(mat.unit_cost)}
                    </td>
                    <td className="py-2 px-3 text-right font-mono font-bold">
                      {formatQty(mat.total_balance)}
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
        size="full"
        icon={<IconPackages size={18} />}
        title={
          editingMat
            ? `Editar Material — ${editingMat.code}`
            : "Novo Material no Catálogo"
        }
        subtitle={
          editingMat
            ? editingMat.name
            : "Cadastro de SKU, especificações técnicas, controle operacional e códigos equivalentes por solicitante."
        }
        bodyClassName="p-5 sm:p-6 bg-muted/10"
        footer={
          <div className="flex w-full flex-wrap items-center justify-between gap-3">
            <div className="text-xs text-muted-foreground">
              <span>
                SKU:{" "}
                <strong className="font-mono font-semibold text-foreground">
                  {code.trim() || "Automático"}
                </strong>
              </span>
              <span className="mx-2">•</span>
              <span>
                Códigos de Solicitante:{" "}
                <strong className="font-mono font-semibold text-foreground">
                  {requesterCodes.filter((rc) => rc.code.trim()).length}
                </strong>
              </span>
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
              <Button
                type="submit"
                form="material-catalog-form"
                size="sm"
                disabled={saving}
              >
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </div>
        }
      >
        <form
          id="material-catalog-form"
          onSubmit={handleSave}
          className="mx-auto max-w-7xl grid grid-cols-1 lg:grid-cols-12 gap-6 text-xs"
        >
          {/* Coluna Esquerda: Identificação, Especificação e Parâmetros de Controle */}
          <div className="lg:col-span-7 space-y-5">
            <div className="rounded-xl border border-border bg-card p-5 space-y-4">
              <div className="border-b border-border pb-3">
                <h4 className="text-sm font-bold text-foreground">
                  Identificação e Classificação do Material
                </h4>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Descrição técnica completa, códigos internos, unidade e parâmetros de estoque.
                </p>
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Descrição Completa do Material *
                </label>
                <ClearableInput
                  autoFocus
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  onClear={() => setName("")}
                  placeholder="Ex.: ONU GPON Dual Band AX3000 Gigabit"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
                <div className="sm:col-span-3">
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Código SKU
                  </label>
                  <ClearableInput
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    onClear={() => setCode("")}
                    placeholder="Auto (MAT-0001)"
                  />
                </div>
                <div className="sm:col-span-3">
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Código Interno / Próprio
                  </label>
                  <ClearableInput
                    value={codeOwn}
                    onChange={(e) => setCodeOwn(e.target.value)}
                    onClear={() => setCodeOwn("")}
                    placeholder="Opcional"
                  />
                </div>
                <div className="sm:col-span-6">
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Nome Curto / Apelido
                  </label>
                  <ClearableInput
                    value={shortName}
                    onChange={(e) => setShortName(e.target.value)}
                    onClear={() => setShortName("")}
                    placeholder="Ex.: ONU Wi-Fi 6"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Unidade de Medida
                  </label>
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
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Departamento / Setor
                  </label>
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
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Estoque Mínimo
                  </label>
                  <ClearableInput
                    type="number"
                    step="0.01"
                    value={minStock}
                    onChange={(e) => setMinStock(e.target.value)}
                    onClear={() => setMinStock("0")}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Custo Unitário (R$)
                  </label>
                  <ClearableInput
                    type="number"
                    step="0.01"
                    value={unitCost}
                    onChange={(e) => setUnitCost(e.target.value)}
                    onClear={() => setUnitCost("0")}
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Observações Técnicas / Notas Internas
                </label>
                <ClearableInput
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  onClear={() => setNotes("")}
                  placeholder="Especificações complementares, fabricante homologado ou instruções de manuseio..."
                />
              </div>
            </div>

            <div className="rounded-xl border border-border bg-card p-5 space-y-3.5">
              <div className="border-b border-border pb-3">
                <h4 className="text-sm font-bold text-foreground">
                  Rastreabilidade e Controle Operacional
                </h4>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Regras de validação de seriais, lotes, visibilidade no aplicativo de campo e bloqueio.
                </p>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="flex items-center justify-between rounded-lg border border-border bg-muted/10 p-3">
                  <div className="pr-3">
                    <div className="font-semibold text-foreground">
                      Exige Número de Série (S/N)
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Rastreabilidade unitária no Estoque Serializado
                    </div>
                  </div>
                  <Switch checked={hasSerial} onCheckedChange={setHasSerial} />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border bg-muted/10 p-3">
                  <div className="pr-3">
                    <div className="font-semibold text-foreground">Controla Lote</div>
                    <div className="text-[11px] text-muted-foreground">
                      Identificação por lote/bobina
                    </div>
                  </div>
                  <Switch checked={hasBatch} onCheckedChange={setHasBatch} />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border bg-muted/10 p-3">
                  <div className="pr-3">
                    <div className="font-semibold text-foreground">
                      Disponível para Aplicação no App
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Exibir nas baixas em campo / RFO
                    </div>
                  </div>
                  <Switch checked={appControl} onCheckedChange={setAppControl} />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border bg-muted/10 p-3">
                  <div className="pr-3">
                    <div className="font-semibold text-foreground">Bloquear Material</div>
                    <div className="text-[11px] text-muted-foreground">
                      Impede novas saídas e requisições
                    </div>
                  </div>
                  <Switch checked={isBlocked} onCheckedChange={setIsBlocked} />
                </div>
              </div>
            </div>
          </div>

          {/* Coluna Direita: Códigos Equivalentes por Solicitante / Cliente */}
          <div className="lg:col-span-5">
            <div className="rounded-xl border border-border bg-card p-5 space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3">
                <div>
                  <h4 className="text-sm font-bold text-foreground">
                    Códigos Equivalentes por Solicitante / Cliente
                  </h4>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    Clique na estrela (★) para definir o código principal do solicitante (1º da lista).
                  </p>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    const defaultPerson = selectedRequester || persons[0];
                    setRequesterCodes((prev) => [
                      ...prev,
                      {
                        requester_person_id: defaultPerson?.id || null,
                        requester_name: defaultPerson?.name || "",
                        code: "",
                      },
                    ]);
                  }}
                >
                  <IconPlus size={14} />
                  <span>Adicionar</span>
                </Button>
              </div>

              {requesterCodes.length === 0 ? (
                <div className="rounded-lg border border-dashed border-border bg-muted/10 px-4 py-8 text-center space-y-2">
                  <p className="text-xs font-medium text-foreground">
                    Nenhum código equivalente vinculado a este material
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    Vincule os códigos SAP / ERP de cada Solicitante para conciliação automática nos Inventários.
                  </p>
                </div>
              ) : (
                <div className="space-y-2.5">
                  {requesterCodes.map((rc, idx) => {
                    const reqKey = getRequesterCodeKey(rc);
                    const firstIdxForRequester = reqKey
                      ? requesterCodes.findIndex((item) => getRequesterCodeKey(item) === reqKey)
                      : idx;
                    const isPrimaryForRequester = firstIdxForRequester === idx;

                    return (
                      <div
                        key={idx}
                        data-testid={`requester-code-row-${idx}`}
                        className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 transition-colors ${
                          isPrimaryForRequester
                            ? "border-primary/40 bg-primary/5"
                            : "border-border bg-muted/10"
                        }`}
                      >
                        <button
                          type="button"
                          onClick={() => promoteRequesterCodeToPrimary(idx)}
                          disabled={isPrimaryForRequester && idx === 0}
                          title={
                            isPrimaryForRequester
                              ? "Código principal deste solicitante"
                              : "Definir como código principal do solicitante"
                          }
                          aria-label={
                            isPrimaryForRequester
                              ? `Código principal do solicitante: ${rc.code || idx + 1}`
                              : `Definir ${rc.code || `código ${idx + 1}`} como principal do solicitante`
                          }
                          className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md border transition-colors ${
                            isPrimaryForRequester
                              ? "border-primary/40 bg-primary/10 text-primary cursor-default"
                              : "border-border bg-background text-muted-foreground hover:text-primary hover:border-primary/40 cursor-pointer"
                          }`}
                        >
                          {isPrimaryForRequester ? (
                            <IconStarFilled size={15} />
                          ) : (
                            <IconStar size={15} />
                          )}
                        </button>

                        <div className="flex-1 min-w-0">
                          <SearchableSelect
                            value={rc.requester_person_id || ""}
                            onChange={(val) => {
                              const p = persons.find((x) => x.id === val);
                              setRequesterCodes((prev) =>
                                prev.map((item, i) =>
                                  i === idx
                                    ? {
                                        ...item,
                                        requester_person_id: val || null,
                                        requester_name: p?.name || "",
                                      }
                                    : item
                                )
                              );
                            }}
                            options={[
                              { value: "", label: "Selecione o solicitante..." },
                              ...persons.map((p) => ({
                                value: p.id,
                                label: `#${p.code} ${p.name}`,
                              })),
                            ]}
                          />
                        </div>

                        <div className="flex-1 min-w-0">
                          <ClearableInput
                            value={rc.code}
                            onChange={(e) =>
                              setRequesterCodes((prev) =>
                                prev.map((item, i) =>
                                  i === idx ? { ...item, code: e.target.value } : item
                                )
                              )
                            }
                            onClear={() =>
                              setRequesterCodes((prev) =>
                                prev.map((item, i) => (i === idx ? { ...item, code: "" } : item))
                              )
                            }
                            placeholder={
                              isPrimaryForRequester
                                ? "Código Principal SAP / Solicitante"
                                : "Código Equivalente SAP / Solicitante"
                            }
                          />
                        </div>

                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          onClick={() =>
                            setRequesterCodes((prev) => prev.filter((_, i) => i !== idx))
                          }
                          className="h-8 w-8 shrink-0 p-0 text-destructive"
                          title="Remover código"
                          aria-label={`Remover código ${rc.code || idx + 1}`}
                        >
                          <IconTrash size={14} />
                        </Button>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {editingMat && (
              <EntityAttachments
                entityType="suprimentos"
                entityId={editingMat.id}
                entityLabel={`${editingMat.code} — ${editingMat.name}`}
                contextGroup="materiais"
                targetRoute="/sup/materiais"
                title="Fotos & Datasheet do Material"
                compact={true}
              />
            )}
          </div>
        </form>
      </Modal>
    </div>
  );
}

export default SuprimentosMateriaisView;
