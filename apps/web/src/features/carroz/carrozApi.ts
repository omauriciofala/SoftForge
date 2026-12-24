import { AXIOS_INSTANCE } from "@/lib/api-client";

export type CarrozStoreStatus = "active" | "suspended";
export type CarrozVehicleStatus = "preparation" | "available" | "reserved" | "sold";
export type CarrozVehicleType = "carros" | "motos" | "caminhoes";
export type CarrozCostCategory = "acquisition" | "preparation" | "documentation" | "other";
export type CarrozLeadStage = "new" | "contacted" | "negotiation" | "won" | "lost";
export type CarrozProposalStatus = "pending" | "accepted" | "rejected" | "expired";
export type CarrozExternalSyncStatus =
  | "pending"
  | "queued"
  | "running"
  | "synced"
  | "blocked_waf"
  | "error";
export type CarrozExternalAgentProfile = "agy" | "claude" | "codex" | "opencode" | "hermes";
export type CarrozVehicleOriginFilter = "all" | "own" | "external";

export interface CarrozExternalSourceSummary {
  id: string;
  name?: string | null;
  whatsapp?: string | null;
  phone?: string | null;
  city?: string | null;
  state?: string | null;
  source_url: string;
  feed_url?: string | null;
  platform_hint: string;
  is_own_stock?: boolean;
  olx_seller_filter?: string | null;
}

export interface CarrozExternalSource {
  id: string;
  workspace_id: string;
  store_id: string;
  source_url: string;
  feed_url?: string | null;
  platform_hint: string;
  name?: string | null;
  whatsapp?: string | null;
  phone?: string | null;
  email?: string | null;
  city?: string | null;
  state?: string | null;
  address?: string | null;
  instagram_url?: string | null;
  notes?: string | null;
  sync_status: CarrozExternalSyncStatus;
  sync_error?: string | null;
  last_synced_at?: string | null;
  vehicles_count: number;
  is_own_stock?: boolean;
  olx_seller_filter?: string | null;
  auto_sync_daily: boolean;
  agent_profile: CarrozExternalAgentProfile;
  last_dev_task_id?: string | null;
  last_dev_task_code?: string | null;
  last_dev_task_status?: string | null;
  sync_engine?: "worker_http" | "agentic" | "assisted" | string | null;
  sync_started_at?: string | null;
  sync_heartbeat_at?: string | null;
  sync_stage?: string | null;
  sync_progress_current?: number | null;
  sync_progress_total?: number | null;
  queue_position?: number | null;
  active_blocking_task_code?: string | null;
  created_at: string;
  updated_at: string;
}

export interface CarrozExternalSourceBatchResponse {
  created: CarrozExternalSource[];
  skipped_urls: string[];
  dispatched_task_codes: string[];
}

export interface CarrozExternalSyncDispatchResponse {
  source: CarrozExternalSource;
  dev_task_id?: string | null;
  dev_task_code?: string | null;
  dispatch_status: string;
  sync_engine?: string | null;
  already_active?: boolean;
  vehicles_processed?: number | null;
  marked_sold?: number | null;
  photos_added?: number | null;
  filtered_professional?: number | null;
  filtered_out_of_region?: number | null;
  filtered_duplicates?: number | null;
  olx_suppressed?: number | null;
  message?: string | null;
}

export interface CarrozExternalSyncCancelResponse {
  source: CarrozExternalSource;
  cancelled_dev_task_code?: string | null;
  message: string;
}

export interface CarrozExternalPhotoBackfillResponse {
  source_id: string;
  vehicles_scanned: number;
  vehicles_updated: number;
  vehicles_without_remote_photos: number;
  photos_added: number;
  photos_failed: number;
  errors: string[];
}

export interface CarrozExternalFeedPreviewItem {
  external_id: string;
  brand: string;
  model: string;
  version?: string | null;
  model_year?: number | null;
  asking_price_cents: number;
  mileage_km: number;
  photos_count: number;
  external_url?: string | null;
}

export interface CarrozExternalFeedTestResponse {
  feed_url: string;
  detected_format: string;
  vehicles_found: number;
  vehicles_with_photos: number;
  total_photos: number;
  store_name?: string | null;
  sample: CarrozExternalFeedPreviewItem[];
  warning?: string | null;
}

export interface CarrozStore {
  id: string;
  workspace_id: string;
  name: string;
  slug: string;
  cnpj?: string | null;
  whatsapp?: string | null;
  phone?: string | null;
  email?: string | null;
  city?: string | null;
  state?: string | null;
  address?: string | null;
  description?: string | null;
  logo_file_id?: string | null;
  logo_url?: string | null;
  status: CarrozStoreStatus;
  suspended_reason?: string | null;
  is_marketplace_visible: boolean;
  created_at: string;
  updated_at: string;
}

export interface CarrozVehiclePhoto {
  id: string;
  vehicle_id: string;
  stored_file_id: string;
  sort_order: number;
  is_cover: boolean;
  url: string;
  public_url?: string | null;
  created_at: string;
}

export interface CarrozVehicleCost {
  id: string;
  workspace_id: string;
  vehicle_id: string;
  category: CarrozCostCategory;
  description: string;
  amount_cents: number;
  incurred_at: string;
  supplier_pessoa_id?: string | null;
  created_at: string;
}

export interface CarrozVehicle {
  id: string;
  workspace_id: string;
  store_id: string;
  slug: string;
  status: CarrozVehicleStatus;
  vehicle_type: CarrozVehicleType;
  brand: string;
  model: string;
  version?: string | null;
  manufacture_year: number;
  model_year: number;
  color?: string | null;
  fuel?: string | null;
  transmission?: string | null;
  mileage_km: number;
  plate?: string | null;
  renavam?: string | null;
  chassis?: string | null;
  fipe_code?: string | null;
  fipe_price_cents?: number | null;
  fipe_reference_month?: string | null;
  asking_price_cents: number;
  acquisition_cost_cents: number;
  preparation_costs_cents: number;
  total_cost_cents: number;
  estimated_net_margin_cents: number;
  description?: string | null;
  origin_sale_id?: string | null;
  is_own_stock?: boolean;
  external_source_id?: string | null;
  external_id?: string | null;
  external_url?: string | null;
  external_seller_name?: string | null;
  external_seller_contact?: string | null;
  external_seller_type?: string | null;
  external_location?: string | null;
  last_seen_at?: string | null;
  external_source_summary?: CarrozExternalSourceSummary | null;
  published_at?: string | null;
  photos: CarrozVehiclePhoto[];
  cover_photo_url?: string | null;
  created_at: string;
  updated_at: string;
}

export interface CarrozVehicleCostsSummary {
  vehicle_id: string;
  acquisition_cost_cents: number;
  preparation_costs_cents: number;
  total_cost_cents: number;
  asking_price_cents: number;
  estimated_net_margin_cents: number;
  items: CarrozVehicleCost[];
}

export interface CarrozLead {
  id: string;
  workspace_id: string;
  store_id: string;
  vehicle_id?: string | null;
  vehicle_label?: string | null;
  vehicle_external_url?: string | null;
  vehicle_external_seller_name?: string | null;
  vehicle_external_seller_contact?: string | null;
  vehicle_external_seller_type?: string | null;
  vehicle_external_location?: string | null;
  external_source_summary?: CarrozExternalSourceSummary | null;
  pessoa_id?: string | null;
  name: string;
  phone: string;
  email?: string | null;
  message?: string | null;
  source: string;
  stage: CarrozLeadStage;
  created_at: string;
  updated_at: string;
}

export interface CarrozProposal {
  id: string;
  workspace_id: string;
  store_id: string;
  vehicle_id: string;
  vehicle_label?: string | null;
  vehicle_external_url?: string | null;
  vehicle_external_seller_name?: string | null;
  vehicle_external_seller_contact?: string | null;
  vehicle_external_seller_type?: string | null;
  vehicle_external_location?: string | null;
  external_source_summary?: CarrozExternalSourceSummary | null;
  lead_id?: string | null;
  lead_name?: string | null;
  offered_price_cents: number;
  financing_requested: boolean;
  has_trade_in: boolean;
  trade_in_description?: string | null;
  trade_in_year?: number | null;
  trade_in_mileage_km?: number | null;
  trade_in_estimated_cents?: number | null;
  status: CarrozProposalStatus;
  notes?: string | null;
  created_at: string;
  updated_at: string;
}

export interface CarrozSale {
  id: string;
  workspace_id: string;
  store_id: string;
  vehicle_id: string;
  vehicle_label?: string | null;
  buyer_pessoa_id: string;
  buyer_name?: string | null;
  seller_pessoa_id?: string | null;
  seller_name?: string | null;
  proposal_id?: string | null;
  sale_price_cents: number;
  commission_cents: number;
  total_cost_cents: number;
  net_margin_cents: number;
  payment_method: string;
  has_trade_in: boolean;
  trade_in_value_cents?: number | null;
  trade_in_vehicle_id?: string | null;
  trade_in_vehicle?: CarrozVehicle | null;
  sold_at: string;
  notes?: string | null;
  created_at: string;
}

export interface FipeBrandItem {
  nome: string;
  valor: string;
}

export interface FipeModelItem {
  modelo: string;
  valor?: string | null;
}

export interface FipeYearItem {
  nome: string;
  valor: string;
}

export interface FipePriceItem {
  valor: string;
  marca: string;
  modelo: string;
  ano_modelo: number;
  combustivel: string;
  codigo_fipe: string;
  mes_referencia: string;
  price_cents?: number | null;
}

export interface FipeDetailItem extends FipePriceItem {
  source?: string | null;
  cached?: boolean;
}

export interface CarrozPublicStoreCard {
  id: string;
  name: string;
  slug: string;
  whatsapp?: string | null;
  phone?: string | null;
  city?: string | null;
  state?: string | null;
  address?: string | null;
  description?: string | null;
  logo_url?: string | null;
  available_count: number;
}

export interface CarrozPublicVehicleCard {
  id: string;
  slug: string;
  vehicle_type: string;
  brand: string;
  model: string;
  version?: string | null;
  manufacture_year: number;
  model_year: number;
  color?: string | null;
  fuel?: string | null;
  transmission?: string | null;
  mileage_km: number;
  fipe_price_cents?: number | null;
  asking_price_cents: number;
  cover_photo_url?: string | null;
  store_name: string;
  store_slug: string;
  store_city?: string | null;
  store_state?: string | null;
  store_whatsapp?: string | null;
  published_at?: string | null;
}

export interface CarrozPublicMarketplaceResponse {
  total: number;
  page: number;
  page_size: number;
  items: CarrozPublicVehicleCard[];
  brands: string[];
  states: string[];
}

export interface CarrozPublicStoreDetailResponse {
  store: CarrozPublicStoreCard;
  vehicles: CarrozPublicVehicleCard[];
}

export interface CarrozPublicVehicleDetailResponse {
  vehicle: CarrozPublicVehicleCard;
  fipe_code?: string | null;
  fipe_reference_month?: string | null;
  description?: string | null;
  photos: string[];
  store: CarrozPublicStoreCard;
}

export interface CarrozPublicSignupPayload {
  full_name: string;
  email: string;
  password: string;
  store_name: string;
  store_slug?: string;
  whatsapp?: string;
  city?: string;
  state?: string;
  cnpj?: string;
}

export interface CarrozPublicSignupResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  workspace_id: string;
  workspace_slug: string;
  store: CarrozStore;
}

export interface CarrozAdminStoreRow {
  id: string;
  workspace_id: string;
  name: string;
  slug: string;
  city?: string | null;
  state?: string | null;
  whatsapp?: string | null;
  status: CarrozStoreStatus;
  suspended_reason?: string | null;
  is_marketplace_visible: boolean;
  vehicles_total: number;
  available_total: number;
  created_at: string;
}

export interface CarrozPessoaOption {
  id: string;
  name: string;
  doc_num?: string | null;
  ct_whatsapp_phone?: string | null;
  ct_main_email?: string | null;
  is_customer?: boolean;
  is_seller?: boolean;
}

export function formatCurrencyBRL(cents: number | null | undefined): string {
  const value = typeof cents === "number" && Number.isFinite(cents) ? cents / 100 : 0;
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
    minimumFractionDigits: 2,
  }).format(value);
}

export function formatKm(km: number | null | undefined): string {
  const value = typeof km === "number" && Number.isFinite(km) ? km : 0;
  return `${new Intl.NumberFormat("pt-BR").format(value)} km`;
}

export const carrozApi = {
  getStore: async (wsId: string): Promise<CarrozStore> => {
    const res = await AXIOS_INSTANCE.get<CarrozStore>(`/api/v1/workspaces/${wsId}/carroz/store`);
    return res.data;
  },
  updateStore: async (wsId: string, data: Partial<CarrozStore>): Promise<CarrozStore> => {
    const res = await AXIOS_INSTANCE.put<CarrozStore>(
      `/api/v1/workspaces/${wsId}/carroz/store`,
      data
    );
    return res.data;
  },
  listVehicles: async (
    wsId: string,
    params?: {
      status?: string;
      q?: string;
      brand?: string;
      origin?: CarrozVehicleOriginFilter;
      external_source_id?: string;
    }
  ): Promise<CarrozVehicle[]> => {
    const res = await AXIOS_INSTANCE.get<CarrozVehicle[]>(
      `/api/v1/workspaces/${wsId}/carroz/vehicles`,
      { params }
    );
    return res.data;
  },
  listExternalSources: async (wsId: string): Promise<CarrozExternalSource[]> => {
    const res = await AXIOS_INSTANCE.get<CarrozExternalSource[]>(
      `/api/v1/workspaces/${wsId}/carroz/external-sources`
    );
    return res.data;
  },
  createExternalSource: async (
    wsId: string,
    data: {
      source_url: string;
      platform_hint?: string | null;
      name?: string | null;
      whatsapp?: string | null;
      phone?: string | null;
      city?: string | null;
      state?: string | null;
      notes?: string | null;
      is_own_stock?: boolean;
      olx_seller_filter?: "private" | "all" | "professional" | null;
      auto_sync_daily?: boolean;
      agent_profile?: CarrozExternalAgentProfile;
      dispatch_now?: boolean;
    }
  ): Promise<CarrozExternalSource> => {
    const res = await AXIOS_INSTANCE.post<CarrozExternalSource>(
      `/api/v1/workspaces/${wsId}/carroz/external-sources`,
      data
    );
    return res.data;
  },
  createExternalSourcesBatch: async (
    wsId: string,
    data: {
      urls: string[];
      agent_profile?: CarrozExternalAgentProfile;
      is_own_stock?: boolean;
      auto_sync_daily?: boolean;
      dispatch_now?: boolean;
    }
  ): Promise<CarrozExternalSourceBatchResponse> => {
    const res = await AXIOS_INSTANCE.post<CarrozExternalSourceBatchResponse>(
      `/api/v1/workspaces/${wsId}/carroz/external-sources/batch`,
      data
    );
    return res.data;
  },
  updateExternalSource: async (
    wsId: string,
    sourceId: string,
    data: Partial<CarrozExternalSource>
  ): Promise<CarrozExternalSource> => {
    const res = await AXIOS_INSTANCE.patch<CarrozExternalSource>(
      `/api/v1/workspaces/${wsId}/carroz/external-sources/${sourceId}`,
      data
    );
    return res.data;
  },
  deleteExternalSource: async (wsId: string, sourceId: string): Promise<void> => {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/carroz/external-sources/${sourceId}`);
  },
  syncExternalSource: async (
    wsId: string,
    sourceId: string,
    data?: { agent_profile?: CarrozExternalAgentProfile; prefer_agent?: boolean }
  ): Promise<CarrozExternalSyncDispatchResponse> => {
    const res = await AXIOS_INSTANCE.post<CarrozExternalSyncDispatchResponse>(
      `/api/v1/workspaces/${wsId}/carroz/external-sources/${sourceId}/sync`,
      data || {}
    );
    return res.data;
  },
  cancelExternalSourceSync: async (
    wsId: string,
    sourceId: string
  ): Promise<CarrozExternalSyncCancelResponse> => {
    const res = await AXIOS_INSTANCE.post<CarrozExternalSyncCancelResponse>(
      `/api/v1/workspaces/${wsId}/carroz/external-sources/${sourceId}/cancel-sync`,
      {}
    );
    return res.data;
  },
  assistedImportExternalSource: async (
    wsId: string,
    sourceId: string,
    data: { raw_content?: string; raw_contents?: string[]; agent_profile?: CarrozExternalAgentProfile }
  ): Promise<CarrozExternalSyncDispatchResponse> => {
    const res = await AXIOS_INSTANCE.post<CarrozExternalSyncDispatchResponse>(
      `/api/v1/workspaces/${wsId}/carroz/external-sources/${sourceId}/assisted-import`,
      data
    );
    return res.data;
  },
  backfillExternalSourcePhotos: async (
    wsId: string,
    sourceId: string,
    limit = 100
  ): Promise<CarrozExternalPhotoBackfillResponse> => {
    const res = await AXIOS_INSTANCE.post<CarrozExternalPhotoBackfillResponse>(
      `/api/v1/workspaces/${wsId}/carroz/external-sources/${sourceId}/backfill-photos`,
      { limit }
    );
    return res.data;
  },
  testExternalSourceFeed: async (
    wsId: string,
    sourceId: string,
    data?: { feed_url?: string | null }
  ): Promise<CarrozExternalFeedTestResponse> => {
    const res = await AXIOS_INSTANCE.post<CarrozExternalFeedTestResponse>(
      `/api/v1/workspaces/${wsId}/carroz/external-sources/${sourceId}/test-feed`,
      data || {}
    );
    return res.data;
  },
  createVehicle: async (wsId: string, data: Record<string, unknown>): Promise<CarrozVehicle> => {
    const res = await AXIOS_INSTANCE.post<CarrozVehicle>(
      `/api/v1/workspaces/${wsId}/carroz/vehicles`,
      data
    );
    return res.data;
  },
  updateVehicle: async (
    wsId: string,
    vehicleId: string,
    data: Record<string, unknown>
  ): Promise<CarrozVehicle> => {
    const res = await AXIOS_INSTANCE.patch<CarrozVehicle>(
      `/api/v1/workspaces/${wsId}/carroz/vehicles/${vehicleId}`,
      data
    );
    return res.data;
  },
  deleteVehicle: async (wsId: string, vehicleId: string): Promise<void> => {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/carroz/vehicles/${vehicleId}`);
  },
  uploadVehiclePhoto: async (
    wsId: string,
    vehicleId: string,
    file: File,
    isCover = false
  ): Promise<CarrozVehiclePhoto> => {
    const form = new FormData();
    form.append("file", file);
    form.append("is_cover", String(isCover));
    const res = await AXIOS_INSTANCE.post<CarrozVehiclePhoto>(
      `/api/v1/workspaces/${wsId}/carroz/vehicles/${vehicleId}/photos`,
      form
    );
    return res.data;
  },
  updateVehiclePhoto: async (
    wsId: string,
    vehicleId: string,
    photoId: string,
    data: { is_cover?: boolean; sort_order?: number }
  ): Promise<CarrozVehiclePhoto> => {
    const res = await AXIOS_INSTANCE.patch<CarrozVehiclePhoto>(
      `/api/v1/workspaces/${wsId}/carroz/vehicles/${vehicleId}/photos/${photoId}`,
      data
    );
    return res.data;
  },
  deleteVehiclePhoto: async (wsId: string, vehicleId: string, photoId: string): Promise<void> => {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${wsId}/carroz/vehicles/${vehicleId}/photos/${photoId}`
    );
  },
  listVehicleCosts: async (wsId: string, vehicleId: string): Promise<CarrozVehicleCostsSummary> => {
    const res = await AXIOS_INSTANCE.get<CarrozVehicleCostsSummary>(
      `/api/v1/workspaces/${wsId}/carroz/vehicles/${vehicleId}/costs`
    );
    return res.data;
  },
  addVehicleCost: async (
    wsId: string,
    vehicleId: string,
    data: { category: CarrozCostCategory; description: string; amount_cents: number; incurred_at?: string }
  ): Promise<CarrozVehicleCost> => {
    const res = await AXIOS_INSTANCE.post<CarrozVehicleCost>(
      `/api/v1/workspaces/${wsId}/carroz/vehicles/${vehicleId}/costs`,
      data
    );
    return res.data;
  },
  deleteVehicleCost: async (wsId: string, vehicleId: string, costId: string): Promise<void> => {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${wsId}/carroz/vehicles/${vehicleId}/costs/${costId}`
    );
  },
  listLeads: async (
    wsId: string,
    params?: { stage?: string; q?: string }
  ): Promise<CarrozLead[]> => {
    const res = await AXIOS_INSTANCE.get<CarrozLead[]>(
      `/api/v1/workspaces/${wsId}/carroz/leads`,
      { params }
    );
    return res.data;
  },
  createLead: async (wsId: string, data: Record<string, unknown>): Promise<CarrozLead> => {
    const res = await AXIOS_INSTANCE.post<CarrozLead>(
      `/api/v1/workspaces/${wsId}/carroz/leads`,
      data
    );
    return res.data;
  },
  updateLead: async (
    wsId: string,
    leadId: string,
    data: Record<string, unknown>
  ): Promise<CarrozLead> => {
    const res = await AXIOS_INSTANCE.patch<CarrozLead>(
      `/api/v1/workspaces/${wsId}/carroz/leads/${leadId}`,
      data
    );
    return res.data;
  },
  deleteLead: async (wsId: string, leadId: string): Promise<void> => {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/carroz/leads/${leadId}`);
  },
  listProposals: async (wsId: string): Promise<CarrozProposal[]> => {
    const res = await AXIOS_INSTANCE.get<CarrozProposal[]>(
      `/api/v1/workspaces/${wsId}/carroz/proposals`
    );
    return res.data;
  },
  createProposal: async (wsId: string, data: Record<string, unknown>): Promise<CarrozProposal> => {
    const res = await AXIOS_INSTANCE.post<CarrozProposal>(
      `/api/v1/workspaces/${wsId}/carroz/proposals`,
      data
    );
    return res.data;
  },
  updateProposal: async (
    wsId: string,
    proposalId: string,
    data: Record<string, unknown>
  ): Promise<CarrozProposal> => {
    const res = await AXIOS_INSTANCE.patch<CarrozProposal>(
      `/api/v1/workspaces/${wsId}/carroz/proposals/${proposalId}`,
      data
    );
    return res.data;
  },
  listSales: async (wsId: string): Promise<CarrozSale[]> => {
    const res = await AXIOS_INSTANCE.get<CarrozSale[]>(
      `/api/v1/workspaces/${wsId}/carroz/sales`
    );
    return res.data;
  },
  sellVehicle: async (
    wsId: string,
    vehicleId: string,
    data: Record<string, unknown>
  ): Promise<CarrozSale> => {
    const res = await AXIOS_INSTANCE.post<CarrozSale>(
      `/api/v1/workspaces/${wsId}/carroz/vehicles/${vehicleId}/sell`,
      data
    );
    return res.data;
  },
  getFipeBrands: async (tipo: CarrozVehicleType): Promise<FipeBrandItem[]> => {
    const res = await AXIOS_INSTANCE.get<FipeBrandItem[]>(`/api/v1/brasilapi/fipe/marcas/${tipo}`);
    return res.data;
  },
  getFipeModels: async (tipo: CarrozVehicleType, brandCode: string): Promise<FipeModelItem[]> => {
    const res = await AXIOS_INSTANCE.get<FipeModelItem[]>(
      `/api/v1/brasilapi/fipe/veiculos/${tipo}/${brandCode}`
    );
    return res.data;
  },
  getFipeYears: async (
    tipo: CarrozVehicleType,
    brandCode: string,
    modelCode: string
  ): Promise<FipeYearItem[]> => {
    const res = await AXIOS_INSTANCE.get<FipeYearItem[]>(
      `/api/v1/brasilapi/fipe/anos/${tipo}/${brandCode}/${encodeURIComponent(modelCode)}`
    );
    return res.data;
  },
  getFipeDetails: async (
    tipo: CarrozVehicleType,
    brandCode: string,
    modelCode: string,
    yearCode: string
  ): Promise<FipeDetailItem> => {
    const res = await AXIOS_INSTANCE.get<FipeDetailItem>(
      `/api/v1/brasilapi/fipe/detalhes/${tipo}/${brandCode}/${encodeURIComponent(modelCode)}/${encodeURIComponent(yearCode)}`
    );
    return res.data;
  },
  getFipePrice: async (fipeCode: string): Promise<FipePriceItem[]> => {
    const res = await AXIOS_INSTANCE.get<FipePriceItem[]>(
      `/api/v1/brasilapi/fipe/preco/${encodeURIComponent(fipeCode)}`
    );
    return res.data;
  },
  getPublicMarketplace: async (
    params?: Record<string, string | number | undefined>
  ): Promise<CarrozPublicMarketplaceResponse> => {
    const res = await AXIOS_INSTANCE.get<CarrozPublicMarketplaceResponse>(
      "/api/v1/public/carroz/marketplace",
      { params }
    );
    return res.data;
  },
  getPublicStore: async (slug: string): Promise<CarrozPublicStoreDetailResponse> => {
    const res = await AXIOS_INSTANCE.get<CarrozPublicStoreDetailResponse>(
      `/api/v1/public/carroz/stores/${encodeURIComponent(slug)}`
    );
    return res.data;
  },
  getPublicVehicle: async (
    storeSlug: string,
    vehicleSlug: string
  ): Promise<CarrozPublicVehicleDetailResponse> => {
    const res = await AXIOS_INSTANCE.get<CarrozPublicVehicleDetailResponse>(
      `/api/v1/public/carroz/stores/${encodeURIComponent(storeSlug)}/vehicles/${encodeURIComponent(vehicleSlug)}`
    );
    return res.data;
  },
  sendPublicLead: async (data: Record<string, unknown>): Promise<{ lead_id: string }> => {
    const res = await AXIOS_INSTANCE.post<{ lead_id: string }>(
      "/api/v1/public/carroz/leads",
      data
    );
    return res.data;
  },
  publicSignup: async (
    payload: CarrozPublicSignupPayload
  ): Promise<CarrozPublicSignupResponse> => {
    const res = await AXIOS_INSTANCE.post<CarrozPublicSignupResponse>(
      "/api/v1/public/carroz/signup",
      payload
    );
    return res.data;
  },
  adminListStores: async (): Promise<CarrozAdminStoreRow[]> => {
    const res = await AXIOS_INSTANCE.get<CarrozAdminStoreRow[]>("/api/v1/admin/carroz/stores");
    return res.data;
  },
  adminSuspendStore: async (storeId: string, reason?: string): Promise<CarrozStore> => {
    const res = await AXIOS_INSTANCE.post<CarrozStore>(
      `/api/v1/admin/carroz/stores/${storeId}/suspend`,
      { reason }
    );
    return res.data;
  },
  adminActivateStore: async (storeId: string): Promise<CarrozStore> => {
    const res = await AXIOS_INSTANCE.post<CarrozStore>(
      `/api/v1/admin/carroz/stores/${storeId}/activate`
    );
    return res.data;
  },
  listPessoas: async (wsId: string): Promise<CarrozPessoaOption[]> => {
    const res = await AXIOS_INSTANCE.get<{ persons: CarrozPessoaOption[] }>(
      `/api/v1/workspaces/${wsId}/pessoas/bootstrap`
    );
    return res.data?.persons || [];
  },
};

export function formatWhatsappHref(raw?: string | null): string | null {
  const digits = (raw || "").replace(/\D/g, "");
  if (!digits) return null;
  const normalized =
    digits.length === 10 || digits.length === 11 ? `55${digits}` : digits;
  return `https://wa.me/${normalized}`;
}

export function isOlxOrigin(
  externalUrl?: string | null,
  externalSourceSummary?: { platform_hint?: string | null; source_url?: string | null } | null,
  sellerType?: string | null
): boolean {
  const hint = (externalSourceSummary?.platform_hint || "").toLowerCase();
  const srcUrl = (externalSourceSummary?.source_url || "").toLowerCase();
  const extUrl = (externalUrl || "").toLowerCase();
  return (
    hint === "olx" ||
    srcUrl.includes("olx.com.br") ||
    extUrl.includes("olx.com.br") ||
    Boolean(sellerType)
  );
}

export function formatVehicleUpper(value?: string | null): string {
  return (value || "").toLocaleUpperCase("pt-BR");
}

export function formatVehicleTitle(vehicle: {
  brand: string;
  model: string;
  version?: string | null;
}): string {
  const base = `${formatVehicleUpper(vehicle.brand)} ${formatVehicleUpper(vehicle.model)}`.trim();
  const ver = vehicle.version ? formatVehicleUpper(vehicle.version).trim() : "";
  return ver ? `${base} ${ver}` : base;
}

export function getCarrozStorefrontUrl(hostname?: string): string {
  const host = (
    typeof hostname === "string"
      ? hostname
      : typeof window !== "undefined"
        ? window.location.hostname
        : ""
  ).toLowerCase();
  return host.startsWith("dev2-") || host.startsWith("dev-")
    ? "https://dev2-carroz.redepronta.com"
    : "https://carroz.redepronta.com";
}

const OLX_MA_CITY_PATHS: Record<string, string> = {
  imperatriz: "regiao-de-imperatriz/imperatriz",
  acailandia: "regiao-de-imperatriz/acailandia",
  balsas: "regiao-de-imperatriz/balsas",
  "joao-lisboa": "regiao-de-imperatriz/joao-lisboa",
  "sao-luis": "regiao-de-sao-luis/sao-luis",
  "sao-jose-de-ribamar": "regiao-de-sao-luis/sao-jose-de-ribamar",
  "paco-do-lumiar": "regiao-de-sao-luis/paco-do-lumiar",
  caxias: "regiao-de-caxias/caxias",
  timon: "regiao-de-caxias/timon",
  codo: "regiao-de-caxias/codo",
};

function slugifyGeo(value: string): string {
  return value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

export function buildOlxRegionalUrl(
  state: string,
  citySpec?: string,
  sellerFilter: "private" | "all" | "professional" = "private"
): string {
  const ufSlug = slugifyGeo(state || "MA") || "ma";
  const cities = (citySpec || "")
    .split(/[,;/]+/)
    .map((c) => slugifyGeo(c))
    .filter(Boolean);
  let base = `https://www.olx.com.br/autos-e-pecas/carros-vans-e-utilitarios/estado-${ufSlug}`;
  if (cities.length === 1 && ufSlug === "ma" && OLX_MA_CITY_PATHS[cities[0]]) {
    base = `${base}/${OLX_MA_CITY_PATHS[cities[0]]}`;
  }
  return sellerFilter === "private" ? `${base}?f=p` : base;
}

export const OLX_CONSOLE_SNIPPET =
  `(()=>{let nextData=null;try{const nd=document.getElementById('__NEXT_DATA__');if(nd)nextData=JSON.parse(nd.textContent||'null');}catch(e){}const isNoise=l=>!l||/R\\$|\\bkm\\b|hoje|ontem|\\d{2}:\\d{2}/i.test(l)||l.length<3;const seen=new Set();const domCards=[...document.querySelectorAll('a[href*="/autos-e-pecas/"]')].map(a=>{const m=a.href.match(/-(\\d{7,12})(?:\\?|$|\\/)/);if(!m||seen.has(m[1]))return null;seen.add(m[1]);const card=a.closest('section,article,li')||a.parentElement?.parentElement||a;const imgs=[...card.querySelectorAll('img')].map(i=>i.dataset?.src||i.src||(i.srcset||'').split(',')[0]?.trim().split(' ')[0]).filter(Boolean);const t=card.innerText||'';const lines=t.split('\\n').map(s=>s.trim()).filter(Boolean);const locEl=card.querySelector('[data-ds-component*="location"],[class*="location"]');const loc=(locEl?.innerText||'').trim()||[...lines].reverse().find(l=>!isNoise(l)&&(l.includes(' - ')||l.includes(',')))||[...lines].reverse().find(l=>!isNoise(l))||'';const title=card.querySelector('h2,h3')?.innerText?.trim()||a.title||lines.find(l=>!/R\\$|\\bkm\\b/i.test(l))||'';return{listId:m[1],url:a.href,subject:title,price:(t.match(/R\\$\\s*[\\d.]+/)||[''])[0],location:loc,professionalAd:/profissional|concession|loja oficial/i.test(t),images:imgs.map(u=>({original:u}))};}).filter(Boolean);const out=JSON.stringify({source:'olx_next_data',url:location.href,nextData,domCards});if(typeof copy==='function'){copy(out);console.log('Carroz OLX copiado!',domCards.length,'cards');}else{navigator.clipboard.writeText(out).then(()=>console.log('Carroz OLX copiado!',domCards.length,'cards'));}})();`;
