import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface SuprimentosUnit {
  id: string;
  workspace_id: string;
  code: number;
  symbol: string;
  name: string;
  allows_fraction: boolean;
  is_active: boolean;
  materials_count: number;
  services_count: number;
  created_at: string;
  updated_at: string;
}

export interface SuprimentosDepartment {
  id: string;
  workspace_id: string;
  code: number;
  name: string;
  description: string | null;
  is_active: boolean;
  materials_count: number;
  depots_count: number;
  created_at: string;
  updated_at: string;
}

export interface SuprimentosOperationType {
  id: string;
  workspace_id: string;
  code: number;
  name: string;
  nature: "ENTRY" | "EXIT" | "TRANSFER" | "ADJUSTMENT";
  requires_serial_validation: boolean;
  requires_document: boolean;
  is_system: boolean;
  is_active: boolean;
  description: string | null;
  operations_count: number;
  created_at: string;
  updated_at: string;
}

export interface SuprimentosJustificationType {
  id: string;
  workspace_id: string;
  code: number;
  name: string;
  description: string | null;
  is_default: boolean;
  is_active: boolean;
  usages_count: number;
  created_at: string;
  updated_at: string;
}

export interface SuprimentosDepot {
  id: string;
  workspace_id: string;
  code: string;
  name: string;
  position_level: number;
  parent_id: string | null;
  parent_name: string | null;
  department_id: string | null;
  department_name: string | null;
  responsible_person_id: string | null;
  responsible_person_name: string | null;
  requester_person_id: string | null;
  requester_person_name: string | null;
  owner_type: string;
  zip_code: string | null;
  street: string | null;
  number: string | null;
  complement: string | null;
  neighborhood: string | null;
  city: string | null;
  state: string | null;
  reference?: string | null;
  gps_lat?: string | null;
  gps_lng?: string | null;
  ibge_code?: string | null;
  segments: string[];
  is_active: boolean;
  notes: string | null;
  children_count: number;
  total_balance_qty: number;
  serials_count: number;
  created_at: string;
  updated_at: string;
}

export interface SuprimentosRequesterCode {
  requester_person_id?: string | null;
  requester_name: string;
  code: string;
}

export interface SuprimentosMaterial {
  id: string;
  workspace_id: string;
  code: string;
  code_own: string | null;
  name: string;
  short_name: string | null;
  legacy_name: string | null;
  unit_id: string | null;
  unit_symbol: string;
  unit_name: string;
  department_id: string | null;
  department_name: string | null;
  has_serial_number: boolean;
  has_batch_number: boolean;
  app_control_enabled: boolean;
  is_blocked: boolean;
  min_stock: number;
  unit_cost: number;
  requester_codes: SuprimentosRequesterCode[];
  notes: string | null;
  total_entries: number;
  total_exits: number;
  total_balance: number;
  applied_ram_qty: number;
  serials_count: number;
  created_at: string;
  updated_at: string;
}

export interface SuprimentosServiceItem {
  id: string;
  workspace_id: string;
  code: string;
  name: string;
  short_name: string | null;
  detail?: string | null;
  unit_id: string | null;
  unit_symbol: string;
  unit_name: string;
  unit_label?: string | null;
  department_id: string | null;
  department_name: string | null;
  lpu_type_id?: number;
  requester_person_id?: string | null;
  requester_person_name?: string | null;
  unit_price: number;
  target_percent?: number;
  worker_price?: number | null;
  tax_code: string | null;
  is_active: boolean;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface SuprimentosDepotBalance {
  depot_id: string;
  depot_code: string;
  depot_name: string;
  entries_qty: number;
  exits_qty: number;
  balance_qty: number;
  applied_ram_qty: number;
}

export interface SuprimentosBalanceRow {
  material_id: string;
  code: string;
  code_own: string | null;
  name: string;
  short_name: string | null;
  unit_symbol: string;
  department_id: string | null;
  department_name: string | null;
  has_serial_number: boolean;
  is_blocked: boolean;
  min_stock: number;
  unit_cost: number;
  total_entries: number;
  total_exits: number;
  total_balance: number;
  applied_ram_qty: number;
  depot_breakdown: SuprimentosDepotBalance[];
}

export interface SuprimentosOperationItem {
  id: string;
  material_id: string;
  material_code: string;
  material_name: string;
  unit_symbol: string;
  has_serial_number: boolean;
  quantity: number;
  unit_cost: number;
  batch_number: string | null;
  serial_numbers: string[];
  notes: string | null;
}

export interface SuprimentosOperation {
  id: string;
  workspace_id: string;
  protocol: string;
  nature: "ENTRY" | "EXIT" | "TRANSFER" | "ADJUSTMENT";
  operation_type_id: string | null;
  operation_type_name: string | null;
  source_depot_id: string | null;
  source_depot_name: string | null;
  target_depot_id: string | null;
  target_depot_name: string | null;
  person_id: string | null;
  person_name: string | null;
  department_id: string | null;
  department_name: string | null;
  document_number: string | null;
  nf_number?: string | null;
  nf_date?: string | null;
  ptr_number?: string | null;
  int_number?: string | null;
  protocol_atrix?: string | null;
  receipt_date?: string | null;
  driver_person_id?: string | null;
  driver_person_name?: string | null;
  driver_description?: string | null;
  receiver_person_id?: string | null;
  receiver_person_name?: string | null;
  receiver_description?: string | null;
  operation_date: string;
  status: string;
  total_items: number;
  total_quantity: number;
  total_cost: number;
  notes: string | null;
  created_by_name: string | null;
  items: SuprimentosOperationItem[];
  created_at: string;
  updated_at: string;
}

export interface SuprimentosSerial {
  id: string;
  workspace_id: string;
  material_id: string;
  material_code: string;
  material_name: string;
  depot_id: string | null;
  depot_name: string | null;
  serial_number: string;
  mac_address: string | null;
  batch_number: string | null;
  status: string;
  last_operation_id: string | null;
  last_operation_protocol: string | null;
  holder_person_id: string | null;
  holder_person_name: string | null;
  work_order_ref: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface SuprimentosInventoryJustificationLine {
  id?: string;
  serial_number: string;
  quantity: number;
  protocol: string;
  work_order_ref: string;
  occurrence_type: string;
  notes: string;
}

export const DEFAULT_INVENTORY_JUSTIFICATION_TYPES = [
  "APLICADO EM CAMPO",
  "MATERIAL EM CARGA",
  "TRANSFERÊNCIA ENTRE DEPÓSITOS (TF)",
  "DEVOLUÇÃO / REVERSA",
  "FURTO / ROUBO / EXTRAVIO (B.O.)",
  "MATERIAL COM DEFEITO / RMA",
  "ERRO DE LANÇAMENTO / SISTEMA",
] as const;

export const INVENTORY_JUSTIFICATION_TYPE_OPTIONS = [
  { value: "", label: "Selecione o tipo..." },
  ...DEFAULT_INVENTORY_JUSTIFICATION_TYPES.map((t) => ({ value: t, label: t })),
] as const;

export const INVENTORY_OCCURRENCE_TYPE_OPTIONS = INVENTORY_JUSTIFICATION_TYPE_OPTIONS;

export interface SuprimentosInventorySnapshotRow {
  material_id: string;
  code: string;
  requester_code?: string;
  name: string;
  has_serial_number: boolean;
  expected_qty: number;
  requester_qty?: number;
  counted_qty: number;
  difference_qty: number;
  requester_difference_qty?: number;
  justifications?: SuprimentosInventoryJustificationLine[];
  justified_qty?: number;
  remaining_to_justify_qty?: number;
}

export function getInventoryRowShortageInitialQty(
  row: SuprimentosInventorySnapshotRow
): number {
  const reqQty = Number(row.requester_qty || 0);
  const counted = Number(row.counted_qty || 0);
  if (reqQty < -1e-6) {
    return reqQty;
  }
  if (reqQty > 1e-6 && counted - reqQty < -1e-6) {
    return counted - reqQty;
  }
  return 0;
}

export interface SuprimentosInventory {
  id: string;
  workspace_id: string;
  protocol: string;
  depot_id: string;
  depot_code: string;
  depot_name: string;
  requester_person_id?: string | null;
  requester_person_name?: string | null;
  responsible_person_id: string | null;
  responsible_person_name: string | null;
  inventory_date: string;
  closed_at: string | null;
  status: "IN_PROGRESS" | "CLOSED";
  is_unified: boolean;
  material_total: number;
  material_counted: number;
  divergent_items: number;
  serial_total: number;
  serial_counted: number;
  divergent_serials: number;
  items_snapshot: SuprimentosInventorySnapshotRow[];
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface SuprimentosRfoCheckFollowup {
  id: string;
  workspace_id: string;
  rfo_check_id: string;
  description: string;
  author_name: string | null;
  followup_date: string;
  legacy_id: number | null;
  created_at: string;
  updated_at: string;
}

export interface SuprimentosRfoCheckFollowupCreate {
  description: string;
  author_name?: string | null;
  followup_date?: string | null;
}

export interface SuprimentosRfoCheck {
  id: string;
  workspace_id: string;
  protocol: string;
  work_order_ref: string;
  material_id: string;
  material_code: string;
  material_name: string;
  unit_symbol: string;
  depot_id: string | null;
  depot_name: string | null;
  technician_person_id: string | null;
  technician_person_name: string | null;
  department_id: string | null;
  department_name: string | null;
  serial_number: string | null;
  quantity_received: number;
  quantity_applied: number;
  quantity_reconciled: number;
  situation: "RECEIVED" | "APPLIED" | "RECONCILED" | "VERIFIED" | "PENDING";
  source_type: "MANUAL" | "UPLOAD" | "APP";
  check_date: string;
  docnum?: string | null;
  discharged_at?: string | null;
  notes: string | null;
  followups_count?: number;
  followups?: SuprimentosRfoCheckFollowup[];
  created_at: string;
  updated_at: string;
}

export interface SuprimentosPersonOption {
  id: string;
  code: number;
  name: string;
  profile_name?: string | null;
  person_type: string;
  is_supplier: boolean;
  is_employee: boolean;
  is_requester: boolean;
}

export interface SuprimentosRefOption {
  id: string;
  name: string;
  subtitle?: string | null;
  is_customer?: boolean;
  is_requester?: boolean;
}

export interface SuprimentosOverviewKPIs {
  total_materials: number;
  total_services: number;
  total_entries: number;
  total_exits: number;
  total_balance: number;
  negative_balance_count: number;
  depots_p1_count: number;
  depots_p2_count: number;
  depots_p3_count: number;
  operations_count: number;
  serials_available_count: number;
  serials_applied_count: number;
  serials_defective_count: number;
  inventories_open_count: number;
  inventories_divergent_count: number;
  rfo_total_received: number;
  rfo_total_applied: number;
  rfo_total_reconciled: number;
  rfo_pending_count: number;
}

export interface SuprimentosBootstrapResponse {
  kpis: SuprimentosOverviewKPIs;
  units: SuprimentosUnit[];
  departments: SuprimentosDepartment[];
  operation_types: SuprimentosOperationType[];
  justification_types?: SuprimentosJustificationType[];
  depots: SuprimentosDepot[];
  materials: SuprimentosMaterial[];
  services: SuprimentosServiceItem[];
  balances: SuprimentosBalanceRow[];
  operations: SuprimentosOperation[];
  serials: SuprimentosSerial[];
  inventories: SuprimentosInventory[];
  rfo_checks: SuprimentosRfoCheck[];
  persons: SuprimentosPersonOption[];
  requesters?: SuprimentosRefOption[];
}

export const EMPTY_SUPRIMENTOS_KPIS: SuprimentosOverviewKPIs = {
  total_materials: 0,
  total_services: 0,
  total_entries: 0,
  total_exits: 0,
  total_balance: 0,
  negative_balance_count: 0,
  depots_p1_count: 0,
  depots_p2_count: 0,
  depots_p3_count: 0,
  operations_count: 0,
  serials_available_count: 0,
  serials_applied_count: 0,
  serials_defective_count: 0,
  inventories_open_count: 0,
  inventories_divergent_count: 0,
  rfo_total_received: 0,
  rfo_total_applied: 0,
  rfo_total_reconciled: 0,
  rfo_pending_count: 0,
};

export async function fetchSuprimentosBootstrap(
  workspaceId: string
): Promise<SuprimentosBootstrapResponse> {
  const res = await AXIOS_INSTANCE.get<SuprimentosBootstrapResponse>(
    `/api/v1/workspaces/${workspaceId}/suprimentos/bootstrap`
  );
  return res.data;
}

export async function fetchRfoFollowups(
  wsId: string,
  rfoId: string
): Promise<SuprimentosRfoCheckFollowup[]> {
  const res = await AXIOS_INSTANCE.get<SuprimentosRfoCheckFollowup[]>(
    `/api/v1/workspaces/${wsId}/suprimentos/rfo-checks/${rfoId}/followups`
  );
  return res.data;
}

export async function createRfoFollowup(
  wsId: string,
  rfoId: string,
  payload: SuprimentosRfoCheckFollowupCreate
): Promise<SuprimentosRfoCheckFollowup> {
  const res = await AXIOS_INSTANCE.post<SuprimentosRfoCheckFollowup>(
    `/api/v1/workspaces/${wsId}/suprimentos/rfo-checks/${rfoId}/followups`,
    payload
  );
  return res.data;
}

export async function deleteRfoFollowup(
  wsId: string,
  rfoId: string,
  followupId: string
): Promise<void> {
  await AXIOS_INSTANCE.delete(
    `/api/v1/workspaces/${wsId}/suprimentos/rfo-checks/${rfoId}/followups/${followupId}`
  );
}

export function isoToBrDate(iso?: string | null): string {
  if (!iso) return "";
  const clean = iso.slice(0, 10);
  const parts = clean.split("-");
  if (parts.length !== 3) return iso;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export function isoToBrDateTime(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return isoToBrDate(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function brDateToIso(br?: string | null): string | null {
  if (!br) return null;
  const clean = br.trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(clean)) return clean;
  const parts = clean.split("/");
  if (parts.length !== 3) return null;
  const [dd, mm, yyyy] = parts;
  if (!dd || !mm || !yyyy || yyyy.length !== 4) return null;
  return `${yyyy}-${mm.padStart(2, "0")}-${dd.padStart(2, "0")}`;
}

export function formatCurrencyBRL(value: number): string {
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
  }).format(Number(value || 0));
}

export function formatQty(value: number): string {
  return new Intl.NumberFormat("pt-BR", {
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  }).format(Number(value || 0));
}

export function formatPhysicalDepotLabel(d: {
  code?: string | null;
  name: string;
}): string {
  const cleanCode = (d.code || "").trim();
  return cleanCode ? `${cleanCode} — ${d.name}` : d.name;
}

export function formatDepotFilterOptionLabel(d: SuprimentosDepot): string {
  if (d.position_level === 1) {
    return `[P1 - Solicitante] ${d.name}`;
  }
  if (d.position_level === 2) {
    return `[P2 - Regional] ${d.name}`;
  }
  return formatPhysicalDepotLabel(d);
}
