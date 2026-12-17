import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface TicketsRefOption {
  id: string;
  name: string;
  subtitle?: string | null;
  is_customer?: boolean;
  is_requester?: boolean;
}

export interface PopRegion {
  id: string;
  workspace_id: string;
  depot_id: string | null;
  depot_name: string | null;
  city: string | null;
  state: string | null;
  region_id: number;
  is_active: boolean;
  points_count: number;
  equipments_count: number;
  created_at: string;
  updated_at: string;
}

export interface PopPoint {
  id: string;
  workspace_id: string;
  pop_id: string | null;
  pop_label: string | null;
  requester_person_id: string | null;
  requester_name: string | null;
  owner_person_id: string | null;
  owner_person_name: string | null;
  contact_person_id: string | null;
  contact_person_name: string | null;
  code: number | null;
  name: string;
  description: string | null;
  gps_lat: string | null;
  gps_lng: string | null;
  room: string | null;
  floor: string | null;
  address_number: string | null;
  address_street: string | null;
  district: string | null;
  zip_code: string | null;
  city: string | null;
  state: string | null;
  ibge_code: string | null;
  owner_name: string | null;
  backbone: string | null;
  local_type: string | null;
  rack_responsible: string | null;
  keys_info: string | null;
  has_dwdm: boolean;
  dwdm_tech: string | null;
  is_monitored: boolean;
  rectifier_brand: string | null;
  rectifier_quantity: number;
  rectifier_capacity: string | null;
  battery_quantity: number;
  battery_capacity: string | null;
  air_quantity: number;
  air_btus: number;
  contact_name: string | null;
  contact_phone: string | null;
  has_raman: boolean;
  is_combined: boolean;
  is_active: boolean;
  equipments_count: number;
  created_at: string;
  updated_at: string;
}

export interface PopEquipmentType {
  id: string;
  workspace_id: string;
  name: string;
  is_active: boolean;
  equipments_count: number;
  created_at: string;
  updated_at: string;
}

export interface PopEquipment {
  id: string;
  workspace_id: string;
  pop_point_id: string;
  pop_point_name: string | null;
  equipment_type_id: string | null;
  equipment_type_name: string | null;
  host_name: string;
  tech_id: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TicketsPopsKpisSummary {
  pops_total: number;
  pop_points_total: number;
  equipment_types_total: number;
  equipments_total: number;
  dwdm_points_total: number;
  monitored_points_total: number;
}

export interface TicketsPopsBootstrapResponse {
  kpis?: TicketsPopsKpisSummary;
  pops: PopRegion[];
  pop_points: PopPoint[];
  equipment_types: PopEquipmentType[];
  equipments: PopEquipment[];
  persons: TicketsRefOption[];
  depots: TicketsRefOption[];
}

export function formatPopRegionLabel(pop: PopRegion): string {
  const loc = [pop.city, pop.state].filter(Boolean).join(" / ");
  if (loc && pop.depot_name) return `${loc} (${pop.depot_name})`;
  return loc || pop.depot_name || `Região #${pop.region_id}`;
}

export const ticketsPopsApi = {
  async getBootstrap(wsId: string): Promise<TicketsPopsBootstrapResponse> {
    const res = await AXIOS_INSTANCE.get<TicketsPopsBootstrapResponse>(
      `/api/v1/workspaces/${wsId}/tickets/pops/bootstrap`
    );
    return res.data;
  },

  async createPop(wsId: string, payload: Record<string, unknown>): Promise<PopRegion> {
    const res = await AXIOS_INSTANCE.post<PopRegion>(
      `/api/v1/workspaces/${wsId}/tickets/pops`,
      payload
    );
    return res.data;
  },
  async updatePop(
    wsId: string,
    id: string,
    payload: Record<string, unknown>
  ): Promise<PopRegion> {
    const res = await AXIOS_INSTANCE.put<PopRegion>(
      `/api/v1/workspaces/${wsId}/tickets/pops/${id}`,
      payload
    );
    return res.data;
  },
  async deletePop(wsId: string, id: string): Promise<void> {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/tickets/pops/${id}`);
  },

  async createPopPoint(wsId: string, payload: Record<string, unknown>): Promise<PopPoint> {
    const res = await AXIOS_INSTANCE.post<PopPoint>(
      `/api/v1/workspaces/${wsId}/tickets/pop-points`,
      payload
    );
    return res.data;
  },
  async updatePopPoint(
    wsId: string,
    id: string,
    payload: Record<string, unknown>
  ): Promise<PopPoint> {
    const res = await AXIOS_INSTANCE.put<PopPoint>(
      `/api/v1/workspaces/${wsId}/tickets/pop-points/${id}`,
      payload
    );
    return res.data;
  },
  async deletePopPoint(wsId: string, id: string): Promise<void> {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/tickets/pop-points/${id}`);
  },

  async createEquipmentType(
    wsId: string,
    payload: Record<string, unknown>
  ): Promise<PopEquipmentType> {
    const res = await AXIOS_INSTANCE.post<PopEquipmentType>(
      `/api/v1/workspaces/${wsId}/tickets/pop-equipment-types`,
      payload
    );
    return res.data;
  },
  async updateEquipmentType(
    wsId: string,
    id: string,
    payload: Record<string, unknown>
  ): Promise<PopEquipmentType> {
    const res = await AXIOS_INSTANCE.put<PopEquipmentType>(
      `/api/v1/workspaces/${wsId}/tickets/pop-equipment-types/${id}`,
      payload
    );
    return res.data;
  },
  async deleteEquipmentType(wsId: string, id: string): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${wsId}/tickets/pop-equipment-types/${id}`
    );
  },

  async createEquipment(
    wsId: string,
    payload: Record<string, unknown>
  ): Promise<PopEquipment> {
    const res = await AXIOS_INSTANCE.post<PopEquipment>(
      `/api/v1/workspaces/${wsId}/tickets/pop-equipments`,
      payload
    );
    return res.data;
  },
  async updateEquipment(
    wsId: string,
    id: string,
    payload: Record<string, unknown>
  ): Promise<PopEquipment> {
    const res = await AXIOS_INSTANCE.put<PopEquipment>(
      `/api/v1/workspaces/${wsId}/tickets/pop-equipments/${id}`,
      payload
    );
    return res.data;
  },
  async deleteEquipment(wsId: string, id: string): Promise<void> {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/tickets/pop-equipments/${id}`);
  },
};
