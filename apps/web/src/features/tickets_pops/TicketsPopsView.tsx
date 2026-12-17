import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconActivity,
  IconBolt,
  IconCpu,
  IconEdit,
  IconKey,
  IconMapPin,
  IconPlus,
  IconRefresh,
  IconServer,
  IconTags,
  IconTrash,
} from "@tabler/icons-react";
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
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { StatusBadge } from "@/components/ui/status-badge";
import { Switch } from "@/components/ui/switch";
import {
  PopEquipment,
  PopEquipmentType,
  PopPoint,
  PopRegion,
  TicketsPopsBootstrapResponse,
  formatPopRegionLabel,
  ticketsPopsApi,
} from "./ticketsPopsApi";

export { FEATURE_META } from "./meta";

type MainTab = "sites" | "equipments" | "base";
type SiteModalTab = "geral" | "gps" | "infra" | "contato";

const LOCAL_TYPES = [
  { value: "Próprio", label: "Próprio" },
  { value: "Colocation", label: "Colocation" },
  { value: "Terceiro", label: "Terceiro" },
];

const UF_OPTIONS = [
  "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA",
  "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN",
  "RS", "RO", "RR", "SC", "SP", "SE", "TO",
];

export function TicketsPopsView() {
  const { activeWorkspace } = useWorkspaces();
  const workspaceId = activeWorkspace?.id;

  const [data, setData] = useState<TicketsPopsBootstrapResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<MainTab>("sites");

  // Filtros Sites
  const [siteSearch, setSiteSearch] = useState("");
  const [requesterFilter, setRequesterFilter] = useState("");
  const [ufFilter, setUfFilter] = useState("");

  // Filtros Equipamentos
  const [eqSearch, setEqSearch] = useState("");
  const [eqSiteFilter, setEqSiteFilter] = useState("");
  const [eqTypeFilter, setEqTypeFilter] = useState("");

  // Filtros Base
  const [baseSearch, setBaseSearch] = useState("");

  // Modal Site / POP Point
  const [siteModalOpen, setSiteModalOpen] = useState(false);
  const [siteModalTab, setSiteModalTab] = useState<SiteModalTab>("geral");
  const [editingSite, setEditingSite] = useState<PopPoint | null>(null);

  // Dados Gerais (TicketsPopPointBase)
  const [siteCode, setSiteCode] = useState("");
  const [siteName, setSiteName] = useState("");
  const [siteDescription, setSiteDescription] = useState("");
  const [sitePopId, setSitePopId] = useState("");
  const [siteRequesterId, setSiteRequesterId] = useState("");
  const [siteOwnerPersonId, setSiteOwnerPersonId] = useState("");
  const [siteOwnerName, setSiteOwnerName] = useState("");
  const [siteLocalType, setSiteLocalType] = useState("Próprio");
  const [siteBackbone, setSiteBackbone] = useState("");
  const [siteIsCombined, setSiteIsCombined] = useState(false);
  const [siteActive, setSiteActive] = useState(true);

  // Localização / GPS
  const [siteZip, setSiteZip] = useState("");
  const [siteStreet, setSiteStreet] = useState("");
  const [siteAddressNumber, setSiteAddressNumber] = useState("");
  const [siteRoom, setSiteRoom] = useState("");
  const [siteFloor, setSiteFloor] = useState("");
  const [siteDistrict, setSiteDistrict] = useState("");
  const [siteCity, setSiteCity] = useState("");
  const [siteState, setSiteState] = useState("");
  const [siteIbgeCode, setSiteIbgeCode] = useState("");
  const [siteGpsLat, setSiteGpsLat] = useState("");
  const [siteGpsLng, setSiteGpsLng] = useState("");

  // Infra / DWDM / Climatização
  const [siteHasDwdm, setSiteHasDwdm] = useState(false);
  const [siteDwdmTech, setSiteDwdmTech] = useState("");
  const [siteHasRaman, setSiteHasRaman] = useState(false);
  const [siteIsMonitored, setSiteIsMonitored] = useState(false);
  const [siteRectifierBrand, setSiteRectifierBrand] = useState("");
  const [siteRectifierQuantity, setSiteRectifierQuantity] = useState("0");
  const [siteRectifierCapacity, setSiteRectifierCapacity] = useState("");
  const [siteBatteryQuantity, setSiteBatteryQuantity] = useState("0");
  const [siteBatteryCapacity, setSiteBatteryCapacity] = useState("");
  const [siteAirQuantity, setSiteAirQuantity] = useState("0");
  const [siteAirBtus, setSiteAirBtus] = useState("0");

  // Contato / Chaves
  const [siteContactPersonId, setSiteContactPersonId] = useState("");
  const [siteContactName, setSiteContactName] = useState("");
  const [siteContactPhone, setSiteContactPhone] = useState("");
  const [siteRackResponsible, setSiteRackResponsible] = useState("");
  const [siteKeysInfo, setSiteKeysInfo] = useState("");

  // Modal Equipamento
  const [eqModalOpen, setEqModalOpen] = useState(false);
  const [editingEq, setEditingEq] = useState<PopEquipment | null>(null);
  const [eqHostName, setEqHostName] = useState("");
  const [eqPopPointId, setEqPopPointId] = useState("");
  const [eqTypeId, setEqTypeId] = useState("");
  const [eqTechId, setEqTechId] = useState("0");
  const [eqActive, setEqActive] = useState(true);

  // Modal Região / POP Base (TicketsPopRead)
  const [popModalOpen, setPopModalOpen] = useState(false);
  const [editingPop, setEditingPop] = useState<PopRegion | null>(null);
  const [popCity, setPopCity] = useState("");
  const [popState, setPopState] = useState("");
  const [popDepotId, setPopDepotId] = useState("");
  const [popRegionId, setPopRegionId] = useState("0");
  const [popActive, setPopActive] = useState(true);

  // Modal Tipo de Equipamento (TicketsPopEquipmentTypeRead)
  const [typeModalOpen, setTypeModalOpen] = useState(false);
  const [editingType, setEditingType] = useState<PopEquipmentType | null>(null);
  const [typeName, setTypeName] = useState("");
  const [typeActive, setTypeActive] = useState(true);

  const [saving, setSaving] = useState(false);

  const loadData = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await ticketsPopsApi.getBootstrap(workspaceId);
      setData(res);
    } catch {
      setErrorMsg("Não foi possível carregar os dados de POPs e infraestrutura.");
    } finally {
      setLoading(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const pops = data?.pops || [];
  const popPoints = data?.pop_points || [];
  const equipmentTypes = data?.equipment_types || [];
  const equipments = data?.equipments || [];
  const persons = data?.persons || [];
  const depots = data?.depots || [];

  const personOptions = useMemo(
    () =>
      persons.map((p) => ({
        value: p.id,
        label: p.name,
        subtitle: p.subtitle || (p.is_requester ? "Solicitante" : undefined),
      })),
    [persons]
  );

  const requesterOptions = useMemo(() => {
    const reqs = persons.filter((p) => p.is_requester);
    const list = reqs.length > 0 ? reqs : persons;
    return list.map((p) => ({
      value: p.id,
      label: p.name,
      subtitle: p.subtitle || undefined,
    }));
  }, [persons]);

  const ufOptionsList = useMemo(() => {
    const present = new Set(
      popPoints.map((p) => (p.state || "").trim().toUpperCase()).filter(Boolean)
    );
    const merged = Array.from(new Set([...present, ...UF_OPTIONS])).sort();
    return merged.map((uf) => ({ value: uf, label: uf }));
  }, [popPoints]);

  const filteredSites = useMemo(() => {
    const q = siteSearch.trim().toLowerCase();
    return popPoints.filter((site) => {
      if (requesterFilter && (site.requester_person_id || "") !== requesterFilter) return false;
      if (ufFilter && (site.state || "").trim().toUpperCase() !== ufFilter) return false;
      if (!q) return true;
      return (
        String(site.code ?? "").toLowerCase().includes(q) ||
        site.name.toLowerCase().includes(q) ||
        (site.description || "").toLowerCase().includes(q) ||
        (site.city || "").toLowerCase().includes(q) ||
        (site.state || "").toLowerCase().includes(q) ||
        (site.pop_label || "").toLowerCase().includes(q) ||
        (site.requester_name || "").toLowerCase().includes(q) ||
        (site.backbone || "").toLowerCase().includes(q) ||
        (site.contact_name || "").toLowerCase().includes(q)
      );
    });
  }, [popPoints, siteSearch, requesterFilter, ufFilter]);

  const filteredEquipments = useMemo(() => {
    const q = eqSearch.trim().toLowerCase();
    return equipments.filter((eq) => {
      if (eqSiteFilter && eq.pop_point_id !== eqSiteFilter) return false;
      if (eqTypeFilter && (eq.equipment_type_id || "") !== eqTypeFilter) return false;
      if (!q) return true;
      return (
        eq.host_name.toLowerCase().includes(q) ||
        String(eq.tech_id ?? "").toLowerCase().includes(q) ||
        (eq.pop_point_name || "").toLowerCase().includes(q) ||
        (eq.equipment_type_name || "").toLowerCase().includes(q)
      );
    });
  }, [equipments, eqSearch, eqSiteFilter, eqTypeFilter]);

  const filteredPops = useMemo(() => {
    const q = baseSearch.trim().toLowerCase();
    if (!q) return pops;
    return pops.filter(
      (p) =>
        (p.city || "").toLowerCase().includes(q) ||
        (p.state || "").toLowerCase().includes(q) ||
        (p.depot_name || "").toLowerCase().includes(q) ||
        String(p.region_id).includes(q)
    );
  }, [pops, baseSearch]);

  const filteredTypes = useMemo(() => {
    const q = baseSearch.trim().toLowerCase();
    if (!q) return equipmentTypes;
    return equipmentTypes.filter((t) => t.name.toLowerCase().includes(q));
  }, [equipmentTypes, baseSearch]);

  // Handlers de Site / POP Point
  const openSiteModal = (site?: PopPoint) => {
    setErrorMsg(null);
    setSiteModalTab("geral");
    if (site) {
      setEditingSite(site);
      setSiteCode(site.code !== null && site.code !== undefined ? String(site.code) : "");
      setSiteName(site.name || "");
      setSiteDescription(site.description || "");
      setSitePopId(site.pop_id || "");
      setSiteRequesterId(site.requester_person_id || "");
      setSiteOwnerPersonId(site.owner_person_id || "");
      setSiteOwnerName(site.owner_name || "");
      setSiteLocalType(site.local_type || "Próprio");
      setSiteBackbone(site.backbone || "");
      setSiteIsCombined(Boolean(site.is_combined));
      setSiteActive(site.is_active);
      setSiteZip(site.zip_code || "");
      setSiteStreet(site.address_street || "");
      setSiteAddressNumber(site.address_number || "");
      setSiteRoom(site.room || "");
      setSiteFloor(site.floor || "");
      setSiteDistrict(site.district || "");
      setSiteCity(site.city || "");
      setSiteState(site.state || "");
      setSiteIbgeCode(site.ibge_code || "");
      setSiteGpsLat(site.gps_lat || "");
      setSiteGpsLng(site.gps_lng || "");
      setSiteHasDwdm(Boolean(site.has_dwdm));
      setSiteDwdmTech(site.dwdm_tech || "");
      setSiteHasRaman(Boolean(site.has_raman));
      setSiteIsMonitored(Boolean(site.is_monitored));
      setSiteRectifierBrand(site.rectifier_brand || "");
      setSiteRectifierQuantity(String(site.rectifier_quantity ?? 0));
      setSiteRectifierCapacity(site.rectifier_capacity || "");
      setSiteBatteryQuantity(String(site.battery_quantity ?? 0));
      setSiteBatteryCapacity(site.battery_capacity || "");
      setSiteAirQuantity(String(site.air_quantity ?? 0));
      setSiteAirBtus(String(site.air_btus ?? 0));
      setSiteContactPersonId(site.contact_person_id || "");
      setSiteContactName(site.contact_name || "");
      setSiteContactPhone(site.contact_phone || "");
      setSiteRackResponsible(site.rack_responsible || "");
      setSiteKeysInfo(site.keys_info || "");
    } else {
      setEditingSite(null);
      setSiteCode("");
      setSiteName("");
      setSiteDescription("");
      setSitePopId(pops[0]?.id || "");
      setSiteRequesterId("");
      setSiteOwnerPersonId("");
      setSiteOwnerName("");
      setSiteLocalType("Próprio");
      setSiteBackbone("");
      setSiteIsCombined(false);
      setSiteActive(true);
      setSiteZip("");
      setSiteStreet("");
      setSiteAddressNumber("");
      setSiteRoom("");
      setSiteFloor("");
      setSiteDistrict("");
      setSiteCity("");
      setSiteState("");
      setSiteIbgeCode("");
      setSiteGpsLat("");
      setSiteGpsLng("");
      setSiteHasDwdm(false);
      setSiteDwdmTech("");
      setSiteHasRaman(false);
      setSiteIsMonitored(false);
      setSiteRectifierBrand("");
      setSiteRectifierQuantity("0");
      setSiteRectifierCapacity("");
      setSiteBatteryQuantity("0");
      setSiteBatteryCapacity("");
      setSiteAirQuantity("0");
      setSiteAirBtus("0");
      setSiteContactPersonId("");
      setSiteContactName("");
      setSiteContactPhone("");
      setSiteRackResponsible("");
      setSiteKeysInfo("");
    }
    setSiteModalOpen(true);
  };

  const handleSaveSite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !siteName.trim()) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      const parsedCode = siteCode.trim() ? Number(siteCode.trim()) : null;
      const payload = {
        pop_id: sitePopId || null,
        requester_person_id: siteRequesterId || null,
        owner_person_id: siteOwnerPersonId || null,
        contact_person_id: siteContactPersonId || null,
        code: parsedCode !== null && !Number.isNaN(parsedCode) ? parsedCode : null,
        name: siteName.trim(),
        description: siteDescription.trim() || null,
        gps_lat: siteGpsLat.trim() || null,
        gps_lng: siteGpsLng.trim() || null,
        room: siteRoom.trim() || null,
        floor: siteFloor.trim() || null,
        address_number: siteAddressNumber.trim() || null,
        address_street: siteStreet.trim() || null,
        district: siteDistrict.trim() || null,
        zip_code: siteZip.trim() || null,
        city: siteCity.trim() || null,
        state: siteState.trim().toUpperCase() || null,
        ibge_code: siteIbgeCode.trim() || null,
        owner_name: siteOwnerName.trim() || null,
        backbone: siteBackbone.trim() || null,
        local_type: siteLocalType || null,
        rack_responsible: siteRackResponsible.trim() || null,
        keys_info: siteKeysInfo.trim() || null,
        has_dwdm: siteHasDwdm,
        dwdm_tech: siteDwdmTech.trim() || null,
        is_monitored: siteIsMonitored,
        rectifier_brand: siteRectifierBrand.trim() || null,
        rectifier_quantity: Number(siteRectifierQuantity || 0),
        rectifier_capacity: siteRectifierCapacity.trim() || null,
        battery_quantity: Number(siteBatteryQuantity || 0),
        battery_capacity: siteBatteryCapacity.trim() || null,
        air_quantity: Number(siteAirQuantity || 0),
        air_btus: Number(siteAirBtus || 0),
        contact_name: siteContactName.trim() || null,
        contact_phone: siteContactPhone.trim() || null,
        has_raman: siteHasRaman,
        is_combined: siteIsCombined,
        is_active: siteActive,
      };
      if (editingSite) {
        await ticketsPopsApi.updatePopPoint(workspaceId, editingSite.id, payload);
      } else {
        await ticketsPopsApi.createPopPoint(workspaceId, payload);
      }
      setSiteModalOpen(false);
      await loadData();
    } catch {
      setErrorMsg("Erro ao salvar Site / POP Point.");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteSite = async (site: PopPoint) => {
    if (!workspaceId) return;
    setErrorMsg(null);
    try {
      await ticketsPopsApi.deletePopPoint(workspaceId, site.id);
      await loadData();
    } catch {
      setErrorMsg("Não foi possível excluir o site selecionado.");
    }
  };

  // Handlers Equipamento
  const openEquipmentModal = (eq?: PopEquipment, prefillSiteId?: string) => {
    setErrorMsg(null);
    if (eq) {
      setEditingEq(eq);
      setEqHostName(eq.host_name);
      setEqPopPointId(eq.pop_point_id);
      setEqTypeId(eq.equipment_type_id || "");
      setEqTechId(String(eq.tech_id ?? 0));
      setEqActive(eq.is_active);
    } else {
      setEditingEq(null);
      setEqHostName("");
      setEqPopPointId(prefillSiteId || popPoints[0]?.id || "");
      setEqTypeId(equipmentTypes[0]?.id || "");
      setEqTechId("0");
      setEqActive(true);
    }
    setEqModalOpen(true);
  };

  const handleSaveEquipment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !eqHostName.trim() || !eqPopPointId) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      const payload = {
        host_name: eqHostName.trim(),
        pop_point_id: eqPopPointId,
        equipment_type_id: eqTypeId || null,
        tech_id: Number(eqTechId || 0),
        is_active: eqActive,
      };
      if (editingEq) {
        await ticketsPopsApi.updateEquipment(workspaceId, editingEq.id, payload);
      } else {
        await ticketsPopsApi.createEquipment(workspaceId, payload);
      }
      setEqModalOpen(false);
      await loadData();
    } catch {
      setErrorMsg("Erro ao salvar equipamento.");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteEquipment = async (eq: PopEquipment) => {
    if (!workspaceId) return;
    setErrorMsg(null);
    try {
      await ticketsPopsApi.deleteEquipment(workspaceId, eq.id);
      await loadData();
    } catch {
      setErrorMsg("Não foi possível excluir o equipamento.");
    }
  };

  // Handlers Região / POP Base
  const openPopModal = (pop?: PopRegion) => {
    setErrorMsg(null);
    if (pop) {
      setEditingPop(pop);
      setPopCity(pop.city || "");
      setPopState(pop.state || "");
      setPopDepotId(pop.depot_id || "");
      setPopRegionId(String(pop.region_id ?? 0));
      setPopActive(pop.is_active);
    } else {
      setEditingPop(null);
      setPopCity("");
      setPopState("");
      setPopDepotId("");
      setPopRegionId("0");
      setPopActive(true);
    }
    setPopModalOpen(true);
  };

  const handleSavePop = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      const payload = {
        depot_id: popDepotId || null,
        city: popCity.trim() || null,
        state: popState.trim().toUpperCase() || null,
        region_id: Number(popRegionId || 0),
        is_active: popActive,
      };
      if (editingPop) {
        await ticketsPopsApi.updatePop(workspaceId, editingPop.id, payload);
      } else {
        await ticketsPopsApi.createPop(workspaceId, payload);
      }
      setPopModalOpen(false);
      await loadData();
    } catch {
      setErrorMsg("Erro ao salvar Região / POP Base.");
    } finally {
      setSaving(false);
    }
  };

  const handleDeletePop = async (pop: PopRegion) => {
    if (!workspaceId) return;
    setErrorMsg(null);
    try {
      await ticketsPopsApi.deletePop(workspaceId, pop.id);
      await loadData();
    } catch {
      setErrorMsg("Não foi possível excluir a Região / POP.");
    }
  };

  // Handlers Tipo de Equipamento
  const openTypeModal = (eqType?: PopEquipmentType) => {
    setErrorMsg(null);
    if (eqType) {
      setEditingType(eqType);
      setTypeName(eqType.name);
      setTypeActive(eqType.is_active);
    } else {
      setEditingType(null);
      setTypeName("");
      setTypeActive(true);
    }
    setTypeModalOpen(true);
  };

  const handleSaveType = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !typeName.trim()) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      const payload = {
        name: typeName.trim(),
        is_active: typeActive,
      };
      if (editingType) {
        await ticketsPopsApi.updateEquipmentType(workspaceId, editingType.id, payload);
      } else {
        await ticketsPopsApi.createEquipmentType(workspaceId, payload);
      }
      setTypeModalOpen(false);
      await loadData();
    } catch {
      setErrorMsg("Erro ao salvar Tipo de Equipamento.");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteType = async (eqType: PopEquipmentType) => {
    if (!workspaceId) return;
    setErrorMsg(null);
    try {
      await ticketsPopsApi.deleteEquipmentType(workspaceId, eqType.id);
      await loadData();
    } catch {
      setErrorMsg("Não foi possível excluir o Tipo de Equipamento.");
    }
  };

  const primaryActionLabel =
    activeTab === "sites"
      ? "Novo Site"
      : activeTab === "equipments"
        ? "Novo Equipamento"
        : "Nova Região";

  const handlePrimaryAction = () => {
    if (activeTab === "sites") openSiteModal();
    else if (activeTab === "equipments") openEquipmentModal();
    else openPopModal();
  };

  const currentTableKey =
    activeTab === "sites"
      ? "tickets_pops_sites"
      : activeTab === "equipments"
        ? "tickets_pops_equipments"
        : "tickets_pops_regions";

  const monitoredOrDwdmCount = useMemo(
    () => popPoints.filter((p) => p.is_monitored || p.has_dwdm).length,
    [popPoints]
  );

  return (
    <div className="space-y-6">
      <ListingHeader
        title="POPs & Infraestrutura"
        subtitle="Sites, infraestrutura física, DWDM e equipamentos de rede."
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
            {activeTab === "base" && (
              <Button type="button" variant="outline" size="sm" onClick={() => openTypeModal()}>
                <IconPlus size={15} />
                <span>Novo Tipo</span>
              </Button>
            )}
            <Button type="button" size="sm" onClick={handlePrimaryAction}>
              <IconPlus size={15} />
              <span>{primaryActionLabel}</span>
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
          label="Total de Sites / POP Points"
          value={data?.kpis?.pop_points_total ?? popPoints.length}
          icon={<IconServer size={18} />}
          variant="default"
        />
        <KpiCard
          label="Equipamentos Ativos"
          value={equipments.filter((e) => e.is_active).length}
          icon={<IconCpu size={18} />}
          variant="success"
        />
        <KpiCard
          label="Regiões / POPs"
          value={data?.kpis?.pops_total ?? pops.length}
          icon={<IconMapPin size={18} />}
          variant="info"
        />
        <KpiCard
          label="Monitorados / DWDM"
          value={monitoredOrDwdmCount}
          icon={<IconActivity size={18} />}
          variant="warning"
        />
      </KpiGrid>

      <ListingFilters
        tabs={[
          { id: "sites", label: "Sites / POP Points", count: popPoints.length },
          { id: "equipments", label: "Equipamentos", count: equipments.length },
          { id: "base", label: "POPs Base & Tipos", count: pops.length + equipmentTypes.length },
        ]}
        activeTab={activeTab}
        onTabChange={(id) => setActiveTab(id as MainTab)}
        search={
          activeTab === "sites"
            ? siteSearch
            : activeTab === "equipments"
              ? eqSearch
              : baseSearch
        }
        onSearchChange={(val) => {
          if (activeTab === "sites") setSiteSearch(val);
          else if (activeTab === "equipments") setEqSearch(val);
          else setBaseSearch(val);
        }}
        searchPlaceholder={
          activeTab === "sites"
            ? "Buscar site por código, nome, cidade, backbone ou solicitante..."
            : activeTab === "equipments"
              ? "Buscar equipamento por hostname, Tech ID, site ou tipo..."
              : "Buscar regiões POP ou tipos de equipamento..."
        }
        tableKey={currentTableKey}
        rightSlot={
          activeTab === "sites" ? (
            <div className="flex items-center gap-2 flex-wrap sm:flex-nowrap">
              <div className="w-48">
                <SearchableSelect
                  value={requesterFilter}
                  onChange={setRequesterFilter}
                  placeholder="Solicitante..."
                  triggerClassName="h-8 text-xs"
                  options={[{ value: "", label: "Todos Solicitantes" }, ...requesterOptions]}
                />
              </div>
              <div className="w-28">
                <SearchableSelect
                  value={ufFilter}
                  onChange={setUfFilter}
                  placeholder="UF..."
                  triggerClassName="h-8 text-xs"
                  options={[{ value: "", label: "Todas UFs" }, ...ufOptionsList]}
                />
              </div>
            </div>
          ) : activeTab === "equipments" ? (
            <div className="flex items-center gap-2 flex-wrap sm:flex-nowrap">
              <div className="w-48">
                <SearchableSelect
                  value={eqSiteFilter}
                  onChange={setEqSiteFilter}
                  placeholder="Site / POP Point..."
                  triggerClassName="h-8 text-xs"
                  options={[
                    { value: "", label: "Todos os Sites" },
                    ...popPoints.map((p) => ({
                      value: p.id,
                      label: p.code ? `${p.code} — ${p.name}` : p.name,
                    })),
                  ]}
                />
              </div>
              <div className="w-40">
                <SearchableSelect
                  value={eqTypeFilter}
                  onChange={setEqTypeFilter}
                  placeholder="Tipo..."
                  triggerClassName="h-8 text-xs"
                  options={[
                    { value: "", label: "Todos os Tipos" },
                    ...equipmentTypes.map((t) => ({
                      value: t.id,
                      label: t.name,
                    })),
                  ]}
                />
              </div>
            </div>
          ) : null
        }
      />

      {activeTab === "sites" && (
        <DataTableCard tableKey="tickets_pops_sites">
          {filteredSites.length === 0 ? (
            <EmptyState
              icon={<IconServer size={28} />}
              title="Nenhum Site / POP Point encontrado"
              description="Cadastre os sites de telecomunicação, infraestrutura elétrica, DWDM e acessos."
              action={
                <Button type="button" size="sm" onClick={() => openSiteModal()}>
                  <IconPlus size={15} />
                  <span>Novo Site</span>
                </Button>
              }
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse">
                <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                  <tr>
                    <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                    <th className="py-2.5 px-3 w-24">Código</th>
                    <th className="py-2.5 px-3">Nome / Site</th>
                    <th className="py-2.5 px-3 w-44">Cidade / UF</th>
                    <th className="py-2.5 px-3 w-32">Tipo Local</th>
                    <th className="py-2.5 px-3 w-48">Infra / DWDM</th>
                    <th className="py-2.5 px-3 w-48">Contato / Backbone</th>
                    <th className="py-2.5 px-3 w-28">Situação</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {filteredSites.map((site) => (
                    <tr key={site.id} className="hover:bg-muted/30 transition-colors">
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openSiteModal(site)}
                          >
                            Editar
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconPlus size={14} />}
                            onClick={() => openEquipmentModal(undefined, site.id)}
                          >
                            Novo Equipamento neste Site
                          </ActionMenuItem>
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => handleDeleteSite(site)}
                          >
                            Excluir
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 font-mono font-semibold text-primary">
                        {site.code !== null && site.code !== undefined ? `#${site.code}` : "—"}
                      </td>
                      <td className="py-2 px-3">
                        <div className="font-medium text-foreground">{site.name}</div>
                        <div className="text-[11px] text-muted-foreground truncate max-w-[260px]">
                          {[site.pop_label, site.requester_name].filter(Boolean).join(" • ") ||
                            "—"}
                        </div>
                      </td>
                      <td className="py-2 px-3 text-muted-foreground">
                        {site.city || site.state
                          ? [site.city, site.state].filter(Boolean).join(" / ")
                          : "—"}
                      </td>
                      <td className="py-2 px-3">
                        <StatusBadge variant="neutral">
                          {site.local_type || "Próprio"}
                        </StatusBadge>
                      </td>
                      <td className="py-2 px-3">
                        <div className="flex flex-wrap items-center gap-1">
                          {site.has_dwdm && <StatusBadge variant="info">DWDM</StatusBadge>}
                          {site.has_raman && <StatusBadge variant="purple">Raman</StatusBadge>}
                          {site.is_monitored && (
                            <StatusBadge variant="success" dot>
                              Monitorado
                            </StatusBadge>
                          )}
                          {!site.has_dwdm && !site.has_raman && !site.is_monitored && (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </div>
                      </td>
                      <td className="py-2 px-3">
                        <div className="font-medium text-foreground truncate max-w-[190px]">
                          {site.contact_name || site.contact_person_name || "—"}
                        </div>
                        <div className="text-[11px] text-muted-foreground truncate max-w-[190px]">
                          {[site.contact_phone, site.backbone].filter(Boolean).join(" • ") || "—"}
                        </div>
                      </td>
                      <td className="py-2 px-3">
                        <StatusBadge variant={site.is_active ? "success" : "neutral"} dot>
                          {site.is_active ? "Ativo" : "Inativo"}
                        </StatusBadge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </DataTableCard>
      )}

      {activeTab === "equipments" && (
        <DataTableCard tableKey="tickets_pops_equipments">
          {filteredEquipments.length === 0 ? (
            <EmptyState
              icon={<IconCpu size={28} />}
              title="Nenhum equipamento cadastrado"
              description="Vincule roteadores, OLTs, switches e transponders DWDM aos Sites / POP Points."
              action={
                <Button type="button" size="sm" onClick={() => openEquipmentModal()}>
                  <IconPlus size={15} />
                  <span>Novo Equipamento</span>
                </Button>
              }
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left border-collapse">
                <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                  <tr>
                    <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                    <th className="py-2.5 px-3">Hostname</th>
                    <th className="py-2.5 px-3 w-64">Site / POP Point</th>
                    <th className="py-2.5 px-3 w-48">Tipo de Equipamento</th>
                    <th className="py-2.5 px-3 w-32">Tech ID</th>
                    <th className="py-2.5 px-3 w-28">Situação</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {filteredEquipments.map((eq) => (
                    <tr key={eq.id} className="hover:bg-muted/30 transition-colors">
                      <td className="py-2 px-3 text-center">
                        <ActionMenu align="left">
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => openEquipmentModal(eq)}
                          >
                            Editar
                          </ActionMenuItem>
                          <ActionMenuDivider />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            variant="danger"
                            onClick={() => handleDeleteEquipment(eq)}
                          >
                            Excluir
                          </ActionMenuItem>
                        </ActionMenu>
                      </td>
                      <td className="py-2 px-3 font-mono font-semibold text-foreground">
                        {eq.host_name}
                      </td>
                      <td className="py-2 px-3 text-foreground">
                        {eq.pop_point_name || "—"}
                      </td>
                      <td className="py-2 px-3">
                        <StatusBadge variant="info">
                          {eq.equipment_type_name || "—"}
                        </StatusBadge>
                      </td>
                      <td className="py-2 px-3 font-mono text-muted-foreground">
                        {eq.tech_id}
                      </td>
                      <td className="py-2 px-3">
                        <StatusBadge variant={eq.is_active ? "success" : "neutral"} dot>
                          {eq.is_active ? "Ativo" : "Inativo"}
                        </StatusBadge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </DataTableCard>
      )}

      {activeTab === "base" && (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-foreground">Regiões / POPs Base</h3>
                <p className="text-xs text-muted-foreground">
                  Agrupamentos regionais e vínculo com depósitos de suprimentos.
                </p>
              </div>
              <Button type="button" size="sm" variant="outline" onClick={() => openPopModal()}>
                <IconPlus size={14} />
                <span>Nova Região</span>
              </Button>
            </div>
            <DataTableCard tableKey="tickets_pops_regions">
              {filteredPops.length === 0 ? (
                <EmptyState
                  icon={<IconMapPin size={24} />}
                  title="Nenhuma região cadastrada"
                  description="Crie regiões POP para agrupar os sites e vincular depósitos."
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left border-collapse">
                    <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                      <tr>
                        <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                        <th className="py-2.5 px-3 w-24">Região</th>
                        <th className="py-2.5 px-3">Cidade / UF</th>
                        <th className="py-2.5 px-3">Depósito</th>
                        <th className="py-2.5 px-3 w-20 text-center">Sites</th>
                        <th className="py-2.5 px-3 w-24">Situação</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {filteredPops.map((pop) => (
                        <tr key={pop.id} className="hover:bg-muted/30 transition-colors">
                          <td className="py-2 px-3 text-center">
                            <ActionMenu align="left">
                              <ActionMenuItem
                                icon={<IconEdit size={14} />}
                                onClick={() => openPopModal(pop)}
                              >
                                Editar
                              </ActionMenuItem>
                              <ActionMenuDivider />
                              <ActionMenuItem
                                icon={<IconTrash size={14} />}
                                variant="danger"
                                onClick={() => handleDeletePop(pop)}
                              >
                                Excluir
                              </ActionMenuItem>
                            </ActionMenu>
                          </td>
                          <td className="py-2 px-3 font-mono font-semibold text-primary">
                            #{pop.region_id}
                          </td>
                          <td className="py-2 px-3 font-medium text-foreground">
                            {[pop.city, pop.state].filter(Boolean).join(" / ") || "—"}
                          </td>
                          <td className="py-2 px-3 text-muted-foreground">
                            {pop.depot_name || "—"}
                          </td>
                          <td className="py-2 px-3 text-center font-mono">
                            {pop.points_count}
                          </td>
                          <td className="py-2 px-3">
                            <StatusBadge variant={pop.is_active ? "success" : "neutral"} dot>
                              {pop.is_active ? "Ativo" : "Inativo"}
                            </StatusBadge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </DataTableCard>
          </div>

          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-bold text-foreground">Tipos de Equipamento</h3>
                <p className="text-xs text-muted-foreground">
                  Classificação técnica (SWITCH, OLT, DWDM, ONU, Roteadores).
                </p>
              </div>
              <Button type="button" size="sm" variant="outline" onClick={() => openTypeModal()}>
                <IconPlus size={14} />
                <span>Novo Tipo</span>
              </Button>
            </div>
            <DataTableCard tableKey="tickets_pops_eq_types">
              {filteredTypes.length === 0 ? (
                <EmptyState
                  icon={<IconTags size={24} />}
                  title="Nenhum tipo cadastrado"
                  description="Cadastre categorias como SWITCH, OLT, DWDM e ONU."
                />
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left border-collapse">
                    <thead className="bg-muted/40 text-muted-foreground font-semibold border-b border-border">
                      <tr>
                        <th className="py-2.5 px-3 w-12 text-center">Ações</th>
                        <th className="py-2.5 px-3">Nome</th>
                        <th className="py-2.5 px-3 w-28 text-center">Equipamentos</th>
                        <th className="py-2.5 px-3 w-24">Situação</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {filteredTypes.map((t) => (
                        <tr key={t.id} className="hover:bg-muted/30 transition-colors">
                          <td className="py-2 px-3 text-center">
                            <ActionMenu align="left">
                              <ActionMenuItem
                                icon={<IconEdit size={14} />}
                                onClick={() => openTypeModal(t)}
                              >
                                Editar
                              </ActionMenuItem>
                              <ActionMenuDivider />
                              <ActionMenuItem
                                icon={<IconTrash size={14} />}
                                variant="danger"
                                onClick={() => handleDeleteType(t)}
                              >
                                Excluir
                              </ActionMenuItem>
                            </ActionMenu>
                          </td>
                          <td className="py-2 px-3 font-medium text-foreground">{t.name}</td>
                          <td className="py-2 px-3 text-center font-mono">
                            {t.equipments_count}
                          </td>
                          <td className="py-2 px-3">
                            <StatusBadge variant={t.is_active ? "success" : "neutral"} dot>
                              {t.is_active ? "Ativo" : "Inativo"}
                            </StatusBadge>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </DataTableCard>
          </div>
        </div>
      )}

      {/* Modal Completo de Site / POP Point */}
      <Modal
        open={siteModalOpen}
        onClose={() => setSiteModalOpen(false)}
        title={editingSite ? "Editar Site / POP Point" : "Novo Site / POP Point"}
        subtitle="Dados do site, coordenadas GPS, energia, DWDM e chaves."
        icon={<IconServer size={18} />}
        size="xl"
        subHeader={
          <div className="inline-flex h-8 items-center gap-1 rounded-md bg-muted/60 p-0.5 border border-border/60">
            {[
              { id: "geral", label: "Dados Gerais", icon: <IconServer size={13} /> },
              { id: "gps", label: "Localização / GPS", icon: <IconMapPin size={13} /> },
              { id: "infra", label: "Infra / DWDM", icon: <IconBolt size={13} /> },
              { id: "contato", label: "Contato / Chaves", icon: <IconKey size={13} /> },
            ].map((tab) => {
              const active = siteModalTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setSiteModalTab(tab.id as SiteModalTab)}
                  className={`h-full inline-flex items-center gap-1.5 rounded px-2.5 text-xs font-semibold transition-all ${
                    active
                      ? "bg-background text-primary shadow-2xs border border-border"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {tab.icon}
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>
        }
        footer={
          <>
            <div className="text-xs text-muted-foreground">
              {siteCode ? `Site #${siteCode}` : "Código gerado automaticamente se vazio"}
            </div>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setSiteModalOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" form="pop-point-form" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="pop-point-form" onSubmit={handleSaveSite} className="space-y-4">
          {siteModalTab === "geral" && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Código Numérico
                  </label>
                  <ClearableInput
                    type="number"
                    min="0"
                    value={siteCode}
                    onChange={(e) => setSiteCode(e.target.value)}
                    onClear={() => setSiteCode("")}
                    placeholder="Auto"
                  />
                </div>
                <div className="sm:col-span-2">
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Nome do Site / POP Point *
                  </label>
                  <ClearableInput
                    value={siteName}
                    onChange={(e) => setSiteName(e.target.value)}
                    onClear={() => setSiteName("")}
                    placeholder="Ex.: POP Centro Campinas - Torre A"
                    required
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Região / POP Base
                  </label>
                  <SearchableSelect
                    value={sitePopId}
                    onChange={setSitePopId}
                    placeholder="Selecione a região..."
                    options={[
                      { value: "", label: "— Nenhuma —" },
                      ...pops.map((p) => ({ value: p.id, label: formatPopRegionLabel(p) })),
                    ]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Solicitante / Operadora
                  </label>
                  <SearchableSelect
                    value={siteRequesterId}
                    onChange={setSiteRequesterId}
                    placeholder="Selecione o solicitante..."
                    options={[{ value: "", label: "— Nenhum —" }, ...requesterOptions]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Tipo de Local
                  </label>
                  <SearchableSelect
                    value={siteLocalType}
                    onChange={setSiteLocalType}
                    clearable={false}
                    options={LOCAL_TYPES}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Proprietário (Pessoa)
                  </label>
                  <SearchableSelect
                    value={siteOwnerPersonId}
                    onChange={setSiteOwnerPersonId}
                    placeholder="Opcional..."
                    options={[{ value: "", label: "— Nenhum —" }, ...personOptions]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Nome Proprietário / Condomínio
                  </label>
                  <ClearableInput
                    value={siteOwnerName}
                    onChange={(e) => setSiteOwnerName(e.target.value)}
                    onClear={() => setSiteOwnerName("")}
                    placeholder="Ex.: Edifício Central"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Backbone / Anel Óptico
                  </label>
                  <ClearableInput
                    value={siteBackbone}
                    onChange={(e) => setSiteBackbone(e.target.value)}
                    onClear={() => setSiteBackbone("")}
                    placeholder="Ex.: Anel Sul-Sudeste"
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Descrição / Observações
                </label>
                <textarea
                  rows={3}
                  value={siteDescription}
                  onChange={(e) => setSiteDescription(e.target.value)}
                  placeholder="Notas operacionais gerais sobre este site..."
                  className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="flex items-center justify-between rounded-lg border border-border p-3">
                  <div>
                    <div className="text-xs font-medium text-foreground">Site Combinado</div>
                    <div className="text-[11px] text-muted-foreground">
                      Compartilha infraestrutura com outra operadora.
                    </div>
                  </div>
                  <Switch checked={siteIsCombined} onCheckedChange={setSiteIsCombined} />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border p-3">
                  <div>
                    <div className="text-xs font-medium text-foreground">Site Ativo</div>
                    <div className="text-[11px] text-muted-foreground">
                      Disponível para chamados e acionamentos.
                    </div>
                  </div>
                  <Switch checked={siteActive} onCheckedChange={setSiteActive} />
                </div>
              </div>
            </div>
          )}

          {siteModalTab === "gps" && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    CEP
                  </label>
                  <MaskedInput
                    mask="cep"
                    value={siteZip}
                    onChange={(e) => setSiteZip(e.target.value)}
                  />
                </div>
                <div className="sm:col-span-2">
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Logradouro
                  </label>
                  <ClearableInput
                    value={siteStreet}
                    onChange={(e) => setSiteStreet(e.target.value)}
                    onClear={() => setSiteStreet("")}
                    placeholder="Rua, Avenida, Rodovia..."
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Número
                  </label>
                  <ClearableInput
                    value={siteAddressNumber}
                    onChange={(e) => setSiteAddressNumber(e.target.value)}
                    onClear={() => setSiteAddressNumber("")}
                    placeholder="S/N"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Andar / Pavimento
                  </label>
                  <ClearableInput
                    value={siteFloor}
                    onChange={(e) => setSiteFloor(e.target.value)}
                    onClear={() => setSiteFloor("")}
                    placeholder="Ex.: Térreo / Cobertura"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Sala / Abrigo
                  </label>
                  <ClearableInput
                    value={siteRoom}
                    onChange={(e) => setSiteRoom(e.target.value)}
                    onClear={() => setSiteRoom("")}
                    placeholder="Ex.: Sala 02"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Bairro
                  </label>
                  <ClearableInput
                    value={siteDistrict}
                    onChange={(e) => setSiteDistrict(e.target.value)}
                    onClear={() => setSiteDistrict("")}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Cidade
                  </label>
                  <ClearableInput
                    value={siteCity}
                    onChange={(e) => setSiteCity(e.target.value)}
                    onClear={() => setSiteCity("")}
                    placeholder="Ex.: Campinas"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    UF
                  </label>
                  <SearchableSelect
                    value={siteState}
                    onChange={setSiteState}
                    placeholder="UF..."
                    options={[{ value: "", label: "—" }, ...ufOptionsList]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Código IBGE
                  </label>
                  <ClearableInput
                    value={siteIbgeCode}
                    onChange={(e) => setSiteIbgeCode(e.target.value)}
                    onClear={() => setSiteIbgeCode("")}
                    className="font-mono"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-lg border border-border bg-muted/20 p-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Latitude (GPS)
                  </label>
                  <ClearableInput
                    value={siteGpsLat}
                    onChange={(e) => setSiteGpsLat(e.target.value)}
                    onClear={() => setSiteGpsLat("")}
                    placeholder="Ex.: -22.905560"
                    className="font-mono"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Longitude (GPS)
                  </label>
                  <ClearableInput
                    value={siteGpsLng}
                    onChange={(e) => setSiteGpsLng(e.target.value)}
                    onClear={() => setSiteGpsLng("")}
                    placeholder="Ex.: -47.060830"
                    className="font-mono"
                  />
                </div>
              </div>
            </div>
          )}

          {siteModalTab === "infra" && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="flex items-center justify-between rounded-lg border border-border p-3">
                  <span className="text-xs font-medium text-foreground">Possui DWDM</span>
                  <Switch checked={siteHasDwdm} onCheckedChange={setSiteHasDwdm} />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border p-3">
                  <span className="text-xs font-medium text-foreground">Amplificação Raman</span>
                  <Switch checked={siteHasRaman} onCheckedChange={setSiteHasRaman} />
                </div>
                <div className="flex items-center justify-between rounded-lg border border-border p-3">
                  <span className="text-xs font-medium text-foreground">Site Monitorado</span>
                  <Switch checked={siteIsMonitored} onCheckedChange={setSiteIsMonitored} />
                </div>
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Tecnologia / Fabricante DWDM
                </label>
                <ClearableInput
                  value={siteDwdmTech}
                  onChange={(e) => setSiteDwdmTech(e.target.value)}
                  onClear={() => setSiteDwdmTech("")}
                  placeholder="Ex.: Padtec LightPad / Huawei OSN"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 rounded-lg border border-border bg-muted/20 p-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Marca Retificador
                  </label>
                  <ClearableInput
                    value={siteRectifierBrand}
                    onChange={(e) => setSiteRectifierBrand(e.target.value)}
                    onClear={() => setSiteRectifierBrand("")}
                    placeholder="Ex.: Delta / Huawei"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Qtd. Retificadores
                  </label>
                  <ClearableInput
                    type="number"
                    min="0"
                    value={siteRectifierQuantity}
                    onChange={(e) => setSiteRectifierQuantity(e.target.value)}
                    onClear={() => setSiteRectifierQuantity("0")}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Capacidade Retificador
                  </label>
                  <ClearableInput
                    value={siteRectifierCapacity}
                    onChange={(e) => setSiteRectifierCapacity(e.target.value)}
                    onClear={() => setSiteRectifierCapacity("")}
                    placeholder="Ex.: 100A / -48Vcc"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Qtd. Baterias
                  </label>
                  <ClearableInput
                    type="number"
                    min="0"
                    value={siteBatteryQuantity}
                    onChange={(e) => setSiteBatteryQuantity(e.target.value)}
                    onClear={() => setSiteBatteryQuantity("0")}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Capacidade Bateria
                  </label>
                  <ClearableInput
                    value={siteBatteryCapacity}
                    onChange={(e) => setSiteBatteryCapacity(e.target.value)}
                    onClear={() => setSiteBatteryCapacity("")}
                    placeholder="Ex.: 150Ah"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Qtd. Ar Condicionado
                  </label>
                  <ClearableInput
                    type="number"
                    min="0"
                    value={siteAirQuantity}
                    onChange={(e) => setSiteAirQuantity(e.target.value)}
                    onClear={() => setSiteAirQuantity("0")}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Potência Ar (BTUs)
                  </label>
                  <ClearableInput
                    type="number"
                    min="0"
                    value={siteAirBtus}
                    onChange={(e) => setSiteAirBtus(e.target.value)}
                    onClear={() => setSiteAirBtus("0")}
                    placeholder="24000"
                  />
                </div>
              </div>
            </div>
          )}

          {siteModalTab === "contato" && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Pessoa de Contato
                  </label>
                  <SearchableSelect
                    value={siteContactPersonId}
                    onChange={setSiteContactPersonId}
                    placeholder="Opcional..."
                    options={[{ value: "", label: "— Nenhuma —" }, ...personOptions]}
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Nome do Contato Local
                  </label>
                  <ClearableInput
                    value={siteContactName}
                    onChange={(e) => setSiteContactName(e.target.value)}
                    onClear={() => setSiteContactName("")}
                    placeholder="Responsável no local"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Telefone de Contato
                  </label>
                  <MaskedInput
                    mask="phone"
                    value={siteContactPhone}
                    onChange={(e) => setSiteContactPhone(e.target.value)}
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Responsável pelo Rack
                  </label>
                  <ClearableInput
                    value={siteRackResponsible}
                    onChange={(e) => setSiteRackResponsible(e.target.value)}
                    onClear={() => setSiteRackResponsible("")}
                    placeholder="Ex.: Equipe NOC / Cliente"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Chaves / Credenciais de Acesso
                  </label>
                  <ClearableInput
                    value={siteKeysInfo}
                    onChange={(e) => setSiteKeysInfo(e.target.value)}
                    onClear={() => setSiteKeysInfo("")}
                    placeholder="Ex.: Portaria / Cadeado senha #..."
                  />
                </div>
              </div>
            </div>
          )}
        </form>
      </Modal>

      {/* Modal de Equipamento */}
      <Modal
        open={eqModalOpen}
        onClose={() => setEqModalOpen(false)}
        title={editingEq ? "Editar Equipamento" : "Novo Equipamento no Site"}
        subtitle="Vincule ativos de rede ao Site / POP Point."
        icon={<IconCpu size={18} />}
        size="md"
        footer={
          <>
            <div />
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setEqModalOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" form="pop-equipment-form" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="pop-equipment-form" onSubmit={handleSaveEquipment} className="space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Hostname *
              </label>
              <ClearableInput
                value={eqHostName}
                onChange={(e) => setEqHostName(e.target.value)}
                onClear={() => setEqHostName("")}
                placeholder="Ex.: SW-CPS-01.rede.net"
                className="font-mono"
                required
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Tech ID (Numérico)
              </label>
              <ClearableInput
                type="number"
                min="0"
                value={eqTechId}
                onChange={(e) => setEqTechId(e.target.value)}
                onClear={() => setEqTechId("0")}
                className="font-mono"
              />
            </div>
          </div>

          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Site / POP Point *
            </label>
            <SearchableSelect
              value={eqPopPointId}
              onChange={setEqPopPointId}
              clearable={false}
              placeholder="Selecione o site..."
              options={popPoints.map((p) => ({
                value: p.id,
                label: p.code ? `${p.code} — ${p.name}` : p.name,
              }))}
            />
          </div>

          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Tipo de Equipamento
            </label>
            <SearchableSelect
              value={eqTypeId}
              onChange={setEqTypeId}
              placeholder="Selecione o tipo..."
              options={[
                { value: "", label: "— Nenhum —" },
                ...equipmentTypes.map((t) => ({
                  value: t.id,
                  label: t.name,
                })),
              ]}
            />
          </div>

          <div className="flex items-center justify-between rounded-lg border border-border p-3">
            <span className="text-xs font-medium text-foreground">Equipamento Ativo</span>
            <Switch checked={eqActive} onCheckedChange={setEqActive} />
          </div>
        </form>
      </Modal>

      {/* Modal Região / POP Base */}
      <Modal
        open={popModalOpen}
        onClose={() => setPopModalOpen(false)}
        title={editingPop ? "Editar Região / POP Base" : "Nova Região / POP Base"}
        icon={<IconMapPin size={18} />}
        size="md"
        footer={
          <>
            <div />
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setPopModalOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" form="pop-region-form" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="pop-region-form" onSubmit={handleSavePop} className="space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-2">
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Cidade
              </label>
              <ClearableInput
                value={popCity}
                onChange={(e) => setPopCity(e.target.value)}
                onClear={() => setPopCity("")}
                placeholder="Ex.: Campinas"
              />
            </div>
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                UF
              </label>
              <SearchableSelect
                value={popState}
                onChange={setPopState}
                placeholder="UF"
                options={[{ value: "", label: "—" }, ...ufOptionsList]}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                ID Região
              </label>
              <ClearableInput
                type="number"
                min="0"
                value={popRegionId}
                onChange={(e) => setPopRegionId(e.target.value)}
                onClear={() => setPopRegionId("0")}
              />
            </div>
            <div className="sm:col-span-2">
              <label className="text-xs font-normal text-muted-foreground block mb-1">
                Depósito Vinculado (Suprimentos)
              </label>
              <SearchableSelect
                value={popDepotId}
                onChange={setPopDepotId}
                placeholder="Selecione o depósito..."
                options={[
                  { value: "", label: "— Nenhum —" },
                  ...depots.map((d) => ({
                    value: d.id,
                    label: d.name,
                  })),
                ]}
              />
            </div>
          </div>

          <div className="flex items-center justify-between rounded-lg border border-border p-3">
            <span className="text-xs font-medium text-foreground">Região Ativa</span>
            <Switch checked={popActive} onCheckedChange={setPopActive} />
          </div>
        </form>
      </Modal>

      {/* Modal Tipo de Equipamento */}
      <Modal
        open={typeModalOpen}
        onClose={() => setTypeModalOpen(false)}
        title={editingType ? "Editar Tipo de Equipamento" : "Novo Tipo de Equipamento"}
        icon={<IconTags size={18} />}
        size="sm"
        footer={
          <>
            <div />
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setTypeModalOpen(false)}
              >
                Cancelar
              </Button>
              <Button type="submit" form="pop-type-form" size="sm" disabled={saving}>
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          </>
        }
      >
        <form id="pop-type-form" onSubmit={handleSaveType} className="space-y-3">
          <div>
            <label className="text-xs font-normal text-muted-foreground block mb-1">
              Nome do Tipo *
            </label>
            <ClearableInput
              value={typeName}
              onChange={(e) => setTypeName(e.target.value)}
              onClear={() => setTypeName("")}
              placeholder="Ex.: SWITCH, OLT, DWDM, ONU"
              required
            />
          </div>

          <div className="flex items-center justify-between rounded-lg border border-border p-3">
            <span className="text-xs font-medium text-foreground">Tipo Ativo</span>
            <Switch checked={typeActive} onCheckedChange={setTypeActive} />
          </div>
        </form>
      </Modal>
    </div>
  );
}

export default TicketsPopsView;
