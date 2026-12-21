import React, { useEffect, useState } from "react";
import {
  IconBan,
  IconBrandWhatsapp,
  IconCar,
  IconCash,
  IconCheck,
  IconCoins,
  IconEdit,
  IconExternalLink,
  IconTrash,
} from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { Input } from "@/components/ui/input";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { useAuth } from "@/features/auth/AuthContext";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  carrozApi,
  formatCurrencyBRL,
  formatKm,
  formatVehicleTitle,
  formatVehicleUpper,
  formatWhatsappHref,
  getCarrozStorefrontUrl,
  isOlxOrigin,
  type CarrozAdminStoreRow,
  type CarrozExternalSource,
  type CarrozLead,
  type CarrozProposal,
  type CarrozSale,
  type CarrozStore,
  type CarrozVehicle,
  type CarrozVehicleOriginFilter,
  type CarrozVehicleStatus,
} from "./carrozApi";
import { ExternalSourcesPanel } from "./components/ExternalSourcesPanel";
import { CarrozLeadsPanel, CarrozProposalsPanel } from "./components/LeadsProposalsPanel";
import { SaleCloseModal } from "./components/SaleCloseModal";
import { VehicleCostsPanel } from "./components/VehicleCostsPanel";
import { VehicleFormDrawer } from "./components/VehicleFormDrawer";

export { FEATURE_META } from "./meta";

export type CarrozPanelTab =
  | "estoque"
  | "vitrines"
  | "leads"
  | "propostas"
  | "vendas"
  | "loja"
  | "moderacao";

const VEHICLE_STATUS_LABELS: Record<CarrozVehicleStatus, string> = {
  preparation: "Preparação",
  available: "Disponível",
  reserved: "Reservado",
  sold: "Vendido",
};

export interface CarrozViewProps {
  forcedSection?: string;
  onSectionChange?: (section: string) => void;
  hideSliceSettings?: boolean;
}

export const CarrozView: React.FC<CarrozViewProps> = ({
  forcedSection,
  onSectionChange,
  hideSliceSettings = false,
}) => {
  const { user } = useAuth();
  const { activeWorkspace } = useWorkspaces();
  const wsId = activeWorkspace?.id || "";

  const [internalTab, setInternalTab] = useState<CarrozPanelTab>("estoque");
  const activeTab = (forcedSection as CarrozPanelTab) || internalTab;

  const setTab = (next: CarrozPanelTab) => {
    setInternalTab(next);
    onSectionChange?.(next);
  };

  // Dados principais
  const [store, setStore] = useState<CarrozStore | null>(null);
  const [vehicles, setVehicles] = useState<CarrozVehicle[]>([]);
  const [externalSources, setExternalSources] = useState<CarrozExternalSource[]>([]);
  const [leads, setLeads] = useState<CarrozLead[]>([]);
  const [proposals, setProposals] = useState<CarrozProposal[]>([]);
  const [sales, setSales] = useState<CarrozSale[]>([]);
  const [adminStores, setAdminStores] = useState<CarrozAdminStoreRow[]>([]);
  const [loading, setLoading] = useState(false);

  // Filtros de estoque
  const [statusFilter, setStatusFilter] = useState("all");
  const [originFilter, setOriginFilter] = useState<CarrozVehicleOriginFilter>("all");
  const [search, setSearch] = useState("");

  // Modais
  const [vehicleModalOpen, setVehicleModalOpen] = useState(false);
  const [editingVehicle, setEditingVehicle] = useState<CarrozVehicle | null>(null);
  const [costsVehicle, setCostsVehicle] = useState<CarrozVehicle | null>(null);
  const [saleVehicle, setSaleVehicle] = useState<CarrozVehicle | null>(null);
  const [saleInitialPrice, setSaleInitialPrice] = useState<number | undefined>(undefined);
  const [saleProposalId, setSaleProposalId] = useState<string | undefined>(undefined);
  const [notice, setNotice] = useState<string | null>(null);

  // Formulário da loja
  const [storeName, setStoreName] = useState("");
  const [storeSlug, setStoreSlug] = useState("");
  const [storeWhatsapp, setStoreWhatsapp] = useState("");
  const [storeCity, setStoreCity] = useState("");
  const [storeState, setStoreState] = useState("");
  const [storeAddress, setStoreAddress] = useState("");
  const [storeDesc, setStoreDesc] = useState("");
  const [savingStore, setSavingStore] = useState(false);

  const loadAll = async () => {
    if (!wsId) return;
    setLoading(true);
    try {
      const [st, vehs, extSrcs, lds, props, sls] = await Promise.all([
        carrozApi.getStore(wsId),
        carrozApi.listVehicles(wsId),
        carrozApi.listExternalSources(wsId).catch(() => [] as CarrozExternalSource[]),
        carrozApi.listLeads(wsId),
        carrozApi.listProposals(wsId),
        carrozApi.listSales(wsId),
      ]);
      setStore(st);
      setStoreName(st.name);
      setStoreSlug(st.slug);
      setStoreWhatsapp(st.whatsapp || "");
      setStoreCity(st.city || "");
      setStoreState(st.state || "");
      setStoreAddress(st.address || "");
      setStoreDesc(st.description || "");
      setVehicles(vehs);
      setExternalSources(extSrcs);
      setLeads(lds);
      setProposals(props);
      setSales(sls);
      if (user?.is_superuser) {
        const adm = await carrozApi.adminListStores();
        setAdminStores(adm);
      }
    } finally {
      setLoading(false);
    }
  };

  const refreshExternalSourcesOnly = async () => {
    if (!wsId) return;
    try {
      const [extSrcs, vehs] = await Promise.all([
        carrozApi.listExternalSources(wsId),
        carrozApi.listVehicles(wsId),
      ]);
      setExternalSources(extSrcs);
      setVehicles(vehs);
    } catch {
      // Falha pontual de polling não interrompe o painel
    }
  };

  useEffect(() => {
    void loadAll();
  }, [wsId]);

  const hasActiveExternalSync = externalSources.some(
    (s) => s.sync_status === "queued" || s.sync_status === "running"
  );

  useEffect(() => {
    if (!wsId || !hasActiveExternalSync) return;
    const timer = window.setInterval(() => {
      void refreshExternalSourcesOnly();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [wsId, hasActiveExternalSync]);

  const isVehicleOwnStock = (v: CarrozVehicle): boolean => {
    if (typeof v.is_own_stock === "boolean") return v.is_own_stock;
    if (!v.external_source_id) return true;
    return Boolean(v.external_source_summary?.is_own_stock);
  };

  const filteredVehicles = vehicles.filter((v) => {
    if (statusFilter !== "all" && v.status !== statusFilter) return false;
    if (originFilter === "own" && !isVehicleOwnStock(v)) return false;
    if (originFilter === "external" && isVehicleOwnStock(v)) return false;
    if (!search.trim()) return true;
    const q = search.trim().toLowerCase();
    return (
      v.brand.toLowerCase().includes(q) ||
      v.model.toLowerCase().includes(q) ||
      (v.version || "").toLowerCase().includes(q) ||
      (v.plate || "").toLowerCase().includes(q) ||
      (v.external_source_summary?.name || "").toLowerCase().includes(q)
    );
  });

  const handleSaveStore = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!wsId) return;
    setSavingStore(true);
    setNotice(null);
    try {
      const updated = await carrozApi.updateStore(wsId, {
        name: storeName.trim(),
        slug: storeSlug.trim(),
        whatsapp: storeWhatsapp.trim() || null,
        city: storeCity.trim() || null,
        state: storeState.trim().toUpperCase() || null,
        address: storeAddress.trim() || null,
        description: storeDesc.trim() || null,
      });
      setStore(updated);
      setNotice("Dados da revenda salvos.");
    } finally {
      setSavingStore(false);
    }
  };

  const handleDeleteVehicle = async (vehicleId: string) => {
    if (!wsId) return;
    await carrozApi.deleteVehicle(wsId, vehicleId);
    void loadAll();
  };

  const handleSellFromProposal = (proposal: CarrozProposal) => {
    const target = vehicles.find((v) => v.id === proposal.vehicle_id);
    if (!target || target.status === "sold") return;
    setSaleVehicle(target);
    setSaleInitialPrice(proposal.offered_price_cents);
    setSaleProposalId(proposal.id);
  };

  const handleModerateStore = async (storeId: string, suspend: boolean) => {
    if (suspend) {
      await carrozApi.adminSuspendStore(storeId, "Suspensa pela administração");
    } else {
      await carrozApi.adminActivateStore(storeId);
    }
    void loadAll();
  };

  const navButtons: Array<{ id: CarrozPanelTab; label: string }> = [
    { id: "estoque", label: "Estoque" },
    { id: "vitrines", label: "Vitrines Externas" },
    { id: "leads", label: "Leads" },
    { id: "propostas", label: "Propostas" },
    { id: "vendas", label: "Vendas" },
    { id: "loja", label: "Loja" },
  ];
  if (user?.is_superuser) {
    navButtons.push({ id: "moderacao", label: "Moderação" });
  }

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Carroz"
        subtitle={store?.name || "Revenda"}
        sliceId="carroz"
        hideSliceSettings={hideSliceSettings}
        primaryActionLabel={activeTab === "estoque" ? "Novo" : undefined}
        onPrimaryAction={() => {
          setEditingVehicle(null);
          setVehicleModalOpen(true);
        }}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {!forcedSection && (
              <div className="inline-flex h-8 items-center gap-0.5 rounded-md bg-muted/60 p-0.5 border border-border">
                {navButtons.map((btn) => (
                  <button
                    key={btn.id}
                    type="button"
                    onClick={() => setTab(btn.id)}
                    className={`h-full rounded px-2.5 text-xs font-medium transition-colors ${
                      activeTab === btn.id
                        ? "bg-background text-foreground shadow-2xs"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {btn.label}
                  </button>
                ))}
              </div>
            )}
            <a
              href={getCarrozStorefrontUrl()}
              target="_blank"
              rel="noopener noreferrer"
              aria-label="Abrir Vitrine Carroz"
              className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-background px-2.5 text-xs font-medium text-foreground transition-colors hover:bg-muted"
            >
              <IconExternalLink size={14} />
              <span>Abrir Carroz</span>
            </a>
          </div>
        }
      />

      {notice && (
        <div className="rounded-md border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700">
          {notice}
        </div>
      )}

      {activeTab === "estoque" && (
        <>
          <ListingFilters
            tabs={[
              { id: "all", label: "Todos", count: vehicles.length },
              {
                id: "preparation",
                label: "Preparação",
                count: vehicles.filter((v) => v.status === "preparation").length,
              },
              {
                id: "available",
                label: "Disponíveis",
                count: vehicles.filter((v) => v.status === "available").length,
              },
              {
                id: "reserved",
                label: "Reservados",
                count: vehicles.filter((v) => v.status === "reserved").length,
              },
              {
                id: "sold",
                label: "Vendidos",
                count: vehicles.filter((v) => v.status === "sold").length,
              },
            ]}
            activeTab={statusFilter}
            onTabChange={setStatusFilter}
            searchValue={search}
            onSearchChange={setSearch}
            searchPlaceholder="Marca, modelo ou placa..."
            tableKey="carroz-vehicles"
            rightSlot={
              <div className="inline-flex h-8 items-center gap-0.5 rounded-md border border-border bg-muted/40 p-0.5">
                {(
                  [
                    { id: "all", label: "Todos" },
                    { id: "own", label: "Estoque Próprio" },
                    { id: "external", label: "Vitrines Externas" },
                  ] as Array<{ id: CarrozVehicleOriginFilter; label: string }>
                ).map((opt) => (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setOriginFilter(opt.id)}
                    className={`h-full rounded px-2 text-[11px] font-medium transition-colors ${
                      originFilter === opt.id
                        ? "bg-background text-foreground shadow-2xs"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            }
          />

          <DataTableCard tableKey="carroz-vehicles">
            {loading && vehicles.length === 0 ? (
              <div className="p-8 text-center text-xs text-muted-foreground">Carregando...</div>
            ) : filteredVehicles.length === 0 ? (
              <EmptyState
                icon={<IconCar size={24} />}
                title="Nenhum veículo no estoque"
                actionLabel="Cadastrar"
                onAction={() => {
                  setEditingVehicle(null);
                  setVehicleModalOpen(true);
                }}
              />
            ) : (
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-border text-left text-muted-foreground">
                    <th className="py-2 px-3 font-medium">Veículo</th>
                    <th className="py-2 px-3 font-medium">Ano</th>
                    <th className="py-2 px-3 font-medium">Km</th>
                    <th className="py-2 px-3 font-medium">Status</th>
                    <th className="py-2 px-3 font-medium text-right">Custo</th>
                    <th className="py-2 px-3 font-medium text-right">Pedido</th>
                    <th className="py-2 px-3 font-medium text-right">Margem</th>
                    <th className="py-2 px-3 w-12" />
                  </tr>
                </thead>
                <tbody>
                  {filteredVehicles.map((veh) => (
                    <tr key={veh.id} className="border-b border-border/60 last:border-0">
                      <td className="py-2 px-3 font-medium">
                        <div className="uppercase">{formatVehicleTitle(veh)}</div>
                        {veh.external_source_id && (
                          <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-normal text-muted-foreground mt-0.5">
                            <span>
                              {isVehicleOwnStock(veh)
                                ? `Estoque Próprio · Sincronizado (${veh.external_source_summary?.name || "Vitrine Própria"})`
                                : isOlxOrigin(
                                      veh.external_url,
                                      veh.external_source_summary,
                                      veh.external_seller_type
                                    )
                                  ? `OLX · Particular${veh.external_seller_name ? ` · ${veh.external_seller_name}` : ""}${veh.external_location ? ` · ${veh.external_location}` : ""}`
                                  : `Origem: ${veh.external_source_summary?.name || "Vitrine Externa"}`}
                            </span>
                            {formatWhatsappHref(veh.external_seller_contact) && (
                              <a
                                href={formatWhatsappHref(veh.external_seller_contact) || "#"}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-emerald-700 hover:underline font-medium"
                              >
                                <IconBrandWhatsapp size={11} />
                                <span>{veh.external_seller_contact}</span>
                              </a>
                            )}
                            {veh.external_url && (
                              <a
                                href={veh.external_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-0.5 text-primary hover:underline"
                              >
                                <span>
                                  {isOlxOrigin(
                                    veh.external_url,
                                    veh.external_source_summary,
                                    veh.external_seller_type
                                  )
                                    ? "Abrir na OLX"
                                    : "Ver anúncio"}
                                </span>
                                <IconExternalLink size={11} />
                              </a>
                            )}
                          </div>
                        )}
                      </td>
                      <td className="py-2 px-3 tabular-nums">
                        {veh.manufacture_year}/{veh.model_year}
                      </td>
                      <td className="py-2 px-3 tabular-nums">{formatKm(veh.mileage_km)}</td>
                      <td className="py-2 px-3">{VEHICLE_STATUS_LABELS[veh.status]}</td>
                      <td className="py-2 px-3 text-right tabular-nums">
                        {formatCurrencyBRL(veh.total_cost_cents)}
                      </td>
                      <td className="py-2 px-3 text-right font-semibold tabular-nums">
                        {formatCurrencyBRL(veh.asking_price_cents)}
                      </td>
                      <td
                        className={`py-2 px-3 text-right font-medium tabular-nums ${
                          veh.estimated_net_margin_cents >= 0
                            ? "text-emerald-600"
                            : "text-destructive"
                        }`}
                      >
                        {formatCurrencyBRL(veh.estimated_net_margin_cents)}
                      </td>
                      <td className="py-2 px-3 text-right">
                        <ActionMenu>
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            onClick={() => {
                              setEditingVehicle(veh);
                              setVehicleModalOpen(true);
                            }}
                          >
                            Editar
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconCoins size={14} />}
                            onClick={() => setCostsVehicle(veh)}
                          >
                            Custos
                          </ActionMenuItem>
                          {isVehicleOwnStock(veh) && veh.status !== "sold" && (
                            <ActionMenuItem
                              icon={<IconCash size={14} />}
                              onClick={() => {
                                setSaleVehicle(veh);
                                setSaleInitialPrice(undefined);
                                setSaleProposalId(undefined);
                              }}
                            >
                              Vender
                            </ActionMenuItem>
                          )}
                          {veh.status !== "sold" && (
                            <ActionMenuItem
                              icon={<IconTrash size={14} />}
                              variant="danger"
                              onClick={() => void handleDeleteVehicle(veh.id)}
                            >
                              Excluir
                            </ActionMenuItem>
                          )}
                        </ActionMenu>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </DataTableCard>
        </>
      )}

      {activeTab === "vitrines" && (
        <ExternalSourcesPanel
          workspaceId={wsId}
          sources={externalSources}
          onRefresh={() => void loadAll()}
          onNotice={setNotice}
        />
      )}

      {activeTab === "leads" && (
        <CarrozLeadsPanel
          workspaceId={wsId}
          leads={leads}
          vehicles={vehicles}
          onRefresh={() => void loadAll()}
        />
      )}

      {activeTab === "propostas" && (
        <CarrozProposalsPanel
          workspaceId={wsId}
          proposals={proposals}
          vehicles={vehicles}
          leads={leads}
          onRefresh={() => void loadAll()}
          onSellFromProposal={handleSellFromProposal}
        />
      )}

      {activeTab === "vendas" && (
        <DataTableCard tableKey="carroz-sales">
          {sales.length === 0 ? (
            <EmptyState title="Nenhuma venda fechada" />
          ) : (
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-left text-muted-foreground">
                  <th className="py-2 px-3 font-medium">Veículo</th>
                  <th className="py-2 px-3 font-medium">Comprador</th>
                  <th className="py-2 px-3 font-medium text-right">Venda</th>
                  <th className="py-2 px-3 font-medium text-right">Comissão</th>
                  <th className="py-2 px-3 font-medium text-right">Lucro</th>
                  <th className="py-2 px-3 font-medium">Troca</th>
                </tr>
              </thead>
              <tbody>
                {sales.map((s) => (
                  <tr key={s.id} className="border-b border-border/60 last:border-0">
                    <td className="py-2 px-3 font-medium uppercase">
                      {s.vehicle_label ? formatVehicleUpper(s.vehicle_label) : "-"}
                    </td>
                    <td className="py-2 px-3">{s.buyer_name || "-"}</td>
                    <td className="py-2 px-3 text-right font-semibold tabular-nums">
                      {formatCurrencyBRL(s.sale_price_cents)}
                    </td>
                    <td className="py-2 px-3 text-right tabular-nums">
                      {formatCurrencyBRL(s.commission_cents)}
                    </td>
                    <td className="py-2 px-3 text-right font-medium tabular-nums">
                      {formatCurrencyBRL(s.net_margin_cents)}
                    </td>
                    <td className="py-2 px-3">
                      {s.trade_in_vehicle ? (
                        <>
                          <span className="uppercase">
                            {formatVehicleUpper(s.trade_in_vehicle.brand)}{" "}
                            {formatVehicleUpper(s.trade_in_vehicle.model)}
                          </span>{" "}
                          (Preparação)
                        </>
                      ) : (
                        "Não"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </DataTableCard>
      )}

      {activeTab === "loja" && (
        <form
          onSubmit={handleSaveStore}
          className="max-w-2xl rounded-lg border border-border bg-card p-5 space-y-4"
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">Nome da revenda</label>
              <Input
                required
                value={storeName}
                onChange={(e) => setStoreName(e.target.value)}
                className="h-9 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Slug</label>
              <Input
                required
                value={storeSlug}
                onChange={(e) => setStoreSlug(e.target.value)}
                className="h-9 text-xs"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs font-medium mb-1">WhatsApp</label>
              <Input
                value={storeWhatsapp}
                onChange={(e) => setStoreWhatsapp(e.target.value)}
                placeholder="5599999998888"
                className="h-9 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Cidade</label>
              <Input
                value={storeCity}
                onChange={(e) => setStoreCity(e.target.value)}
                className="h-9 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">UF</label>
              <Input
                maxLength={2}
                value={storeState}
                onChange={(e) => setStoreState(e.target.value.toUpperCase())}
                className="h-9 text-xs uppercase"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium mb-1">Endereço</label>
            <Input
              value={storeAddress}
              onChange={(e) => setStoreAddress(e.target.value)}
              className="h-9 text-xs"
            />
          </div>

          <div>
            <label className="block text-xs font-medium mb-1">Descrição</label>
            <textarea
              rows={3}
              value={storeDesc}
              onChange={(e) => setStoreDesc(e.target.value)}
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs"
            />
          </div>

          <div className="flex justify-end">
            <Button type="submit" size="sm" disabled={savingStore}>
              {savingStore ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        </form>
      )}

      {activeTab === "moderacao" && user?.is_superuser && (
        <DataTableCard tableKey="carroz-admin-stores">
          {adminStores.length === 0 ? (
            <EmptyState title="Nenhuma revenda cadastrada" />
          ) : (
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-border text-left text-muted-foreground">
                  <th className="py-2 px-3 font-medium">Revenda</th>
                  <th className="py-2 px-3 font-medium">Slug</th>
                  <th className="py-2 px-3 font-medium">Cidade</th>
                  <th className="py-2 px-3 font-medium text-right">Estoque</th>
                  <th className="py-2 px-3 font-medium">Status</th>
                  <th className="py-2 px-3 w-12" />
                </tr>
              </thead>
              <tbody>
                {adminStores.map((st) => (
                  <tr key={st.id} className="border-b border-border/60 last:border-0">
                    <td className="py-2 px-3 font-medium">{st.name}</td>
                    <td className="py-2 px-3">/{st.slug}</td>
                    <td className="py-2 px-3">{[st.city, st.state].filter(Boolean).join(" - ") || "-"}</td>
                    <td className="py-2 px-3 text-right tabular-nums">
                      {st.available_total}/{st.vehicles_total}
                    </td>
                    <td className="py-2 px-3">
                      {st.status === "active" ? "Ativa" : "Suspensa"}
                    </td>
                    <td className="py-2 px-3 text-right">
                      <ActionMenu>
                        {st.status === "active" ? (
                          <ActionMenuItem
                            icon={<IconBan size={14} />}
                            variant="danger"
                            onClick={() => void handleModerateStore(st.id, true)}
                          >
                            Suspender
                          </ActionMenuItem>
                        ) : (
                          <ActionMenuItem
                            icon={<IconCheck size={14} />}
                            onClick={() => void handleModerateStore(st.id, false)}
                          >
                            Reativar
                          </ActionMenuItem>
                        )}
                      </ActionMenu>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </DataTableCard>
      )}

      <VehicleFormDrawer
        open={vehicleModalOpen}
        workspaceId={wsId}
        vehicle={editingVehicle}
        onClose={() => setVehicleModalOpen(false)}
        onSaved={() => void loadAll()}
      />

      <VehicleCostsPanel
        open={Boolean(costsVehicle)}
        workspaceId={wsId}
        vehicle={costsVehicle}
        onClose={() => setCostsVehicle(null)}
        onChanged={() => void loadAll()}
      />

      <SaleCloseModal
        open={Boolean(saleVehicle)}
        workspaceId={wsId}
        vehicle={saleVehicle}
        initialPriceCents={saleInitialPrice}
        proposalId={saleProposalId}
        onClose={() => setSaleVehicle(null)}
        onSold={(sale) => {
          if (sale.trade_in_vehicle) {
            setNotice(
              `Venda confirmada. Veículo na troca (${formatVehicleUpper(sale.trade_in_vehicle.brand)} ${formatVehicleUpper(sale.trade_in_vehicle.model)}) entrou no estoque em Preparação.`
            );
          } else {
            setNotice("Venda confirmada com sucesso.");
          }
          void loadAll();
        }}
      />
    </div>
  );
};

export default CarrozView;
