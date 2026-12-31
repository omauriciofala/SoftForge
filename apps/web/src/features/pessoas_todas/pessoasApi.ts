import { AXIOS_INSTANCE } from "@/lib/api-client";
import { normalizeSearchText, normalizeUppercaseText } from "@/lib/text";

export interface PessoasGroupSummary {
  id: string;
  name: string;
  color: string;
}

export interface PessoasGroup {
  id: string;
  workspace_id: string;
  name: string;
  description: string | null;
  color: string;
  status: boolean;
  members_count: number;
  is_trashed: boolean;
  deleted_at: string | null;
  deleted_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface PessoasOrganizationContactRef {
  id: string;
  name: string;
  phone?: string | null;
  channel: string;
  wa_identity: string;
  person_id?: string | null;
}

export interface PessoasPerson {
  id: string;
  workspace_id: string;
  code: number;
  name: string;
  slug?: string;
  profile_name: string | null;
  doc_num: string | null;
  person_type: "PF" | "PJ" | "ND";
  status: "active" | "inactive" | "blocked";
  register_date: string;

  // PF
  pf_rg: string | null;
  pf_birth_date: string | null;
  pf_gender: string | null;
  mother_name: string | null;
  father_name: string | null;
  place_of_birth: string | null;
  education_level: string | null;
  marital_status: string | null;

  // PJ
  pj_state_number: string | null;
  pj_city_number: string | null;
  pj_foundation_date: string | null;
  pj_cnae: string | null;

  // Contatos
  ct_main_email: string | null;
  ct_website_url: string | null;
  ct_mobile_phone: string | null;
  ct_whatsapp_phone: string | null;
  ct_landline_phone: string | null;

  // Endereço
  addr_postcode: string | null;
  addr_street: string | null;
  addr_number: string | null;
  addr_complement: string | null;
  addr_neighborhood: string | null;
  addr_city: string | null;
  addr_state: string | null;
  addr_ibge_code: string | null;

  // 10 Papéis
  is_customer: boolean;
  is_supplier: boolean;
  is_employee: boolean;
  is_outsourced: boolean;
  is_seller: boolean;
  is_driver: boolean;
  is_carrier: boolean;
  is_requester: boolean;
  is_user: boolean;
  is_contact: boolean;

  notes: string | null;

  // Integrações
  user_id?: string | null;
  user_email?: string | null;
  workspace_role?: string | null;
  custom_role_key?: string | null;
  workspace_role_label?: string | null;
  access_suspended?: boolean;
  financas_party_id: string | null;
  whatsapp_contact_id: string | null;
  whatsapp_contact_name: string | null;
  organization_contacts?: PessoasOrganizationContactRef[];
  financial_entries_count: number;
  documents_count?: number;
  groups: PessoasGroupSummary[];
  group_ids: string[];

  // Lixeira
  is_trashed: boolean;
  deleted_at: string | null;
  deleted_by_name: string | null;

  created_at: string;
  updated_at: string;
}

export interface PessoasOverviewKPIs {
  total_active: number;
  total_trashed: number;
  pf_count: number;
  pj_count: number;
  nd_count: number;
  customers_count: number;
  suppliers_count: number;
  employees_count: number;
  users_count?: number;
  contacts_count?: number;
  groups_count: number;
  whatsapp_linked_count: number;
  financas_linked_count: number;
}

export interface PessoasBootstrapResponse {
  kpis: PessoasOverviewKPIs;
  persons: PessoasPerson[];
  groups: PessoasGroup[];
  education_levels: string[];
  marital_statuses: string[];
}

export interface PessoasDependencyItem {
  key: string;
  label: string;
  count: number;
}

export interface PessoasDependenciesResponse {
  person_id: string;
  person_name: string;
  can_hard_delete: boolean;
  restrictions: string[];
  movable_resources: PessoasDependencyItem[];
}

export interface PessoasMoveResponse {
  source_person_id: string;
  target_person_id: string;
  moved_financial_entries: number;
  moved_groups: number;
  moved_whatsapp_link: boolean;
  merged_roles: boolean;
  source_trashed: boolean;
}

export type PessoasInviteStatus = "pending" | "used" | "expired" | "revoked";

export interface PessoasInviteRead {
  id: string;
  token: string;
  default_role: string;
  roles: string[];
  invite_mode: string;
  status: PessoasInviteStatus;
  expires_at: string;
  registration_path: string;
  conversa_contact_id?: string | null;
  conversa_contact_name?: string | null;
  person_id?: string | null;
  person_name?: string | null;
  note?: string | null;
  created_by_name?: string | null;
  used_at?: string | null;
  revoked_at?: string | null;
  revoked_by_name?: string | null;
  created_at?: string | null;
}

export interface PessoasInviteCreatePayload {
  roles: string[];
  default_role?: string;
  expires_in_hours: 24 | 48 | 168;
  conversa_contact_id?: string | null;
  invite_mode?: "basic_person";
  note?: string | null;
}

export interface InviteRoleOption {
  value: string;
  label: string;
}

export const INVITE_ROLE_DEFINITIONS: InviteRoleOption[] = [
  { value: "customer", label: "Cliente" },
  { value: "supplier", label: "Fornecedor" },
  { value: "employee", label: "Colaborador" },
  { value: "contact", label: "Contato" },
  { value: "outsourced", label: "Terceirizado" },
  { value: "seller", label: "Vendedor" },
  { value: "driver", label: "Motorista" },
  { value: "carrier", label: "Transportadora" },
  { value: "requester", label: "Solicitante" },
];

export async function listRegistrationInvites(
  workspaceId: string
): Promise<PessoasInviteRead[]> {
  const res = await AXIOS_INSTANCE.get<PessoasInviteRead[]>(
    `/api/v1/workspaces/${workspaceId}/pessoas/invites`
  );
  return res.data || [];
}

export async function createRegistrationInvite(
  workspaceId: string,
  payload: PessoasInviteCreatePayload
): Promise<PessoasInviteRead> {
  const res = await AXIOS_INSTANCE.post<PessoasInviteRead>(
    `/api/v1/workspaces/${workspaceId}/pessoas/invites`,
    payload
  );
  return res.data;
}

export async function revokeRegistrationInvite(
  workspaceId: string,
  inviteId: string
): Promise<PessoasInviteRead> {
  const res = await AXIOS_INSTANCE.post<PessoasInviteRead>(
    `/api/v1/workspaces/${workspaceId}/pessoas/invites/${inviteId}/revoke`
  );
  return res.data;
}

export interface RoleDefinition {
  key:
    | "is_customer"
    | "is_supplier"
    | "is_employee"
    | "is_outsourced"
    | "is_seller"
    | "is_driver"
    | "is_carrier"
    | "is_requester"
    | "is_user"
    | "is_contact";
  filterValue: string;
  label: string;
  shortLabel: string;
}

export const DEFAULT_EDUCATION_LEVELS: string[] = [
  "Ensino Fundamental Incompleto",
  "Ensino Fundamental Completo",
  "Ensino Médio Incompleto",
  "Ensino Médio Completo",
  "Ensino Técnico",
  "Ensino Superior Incompleto",
  "Ensino Superior Completo",
  "Pós-Graduação / MBA",
  "Mestrado / Doutorado",
];

export const DEFAULT_MARITAL_STATUSES: string[] = [
  "Solteiro(a)",
  "Casado(a)",
  "União Estável",
  "Divorciado(a)",
  "Separado(a)",
  "Viúvo(a)",
];

export const PERSON_ROLE_DEFINITIONS: RoleDefinition[] = [
  { key: "is_customer", filterValue: "customer", label: "Cliente", shortLabel: "Cliente" },
  { key: "is_supplier", filterValue: "supplier", label: "Fornecedor", shortLabel: "Fornecedor" },
  { key: "is_employee", filterValue: "employee", label: "Colaborador / Funcionário", shortLabel: "Colaborador" },
  { key: "is_contact", filterValue: "contact", label: "Contato", shortLabel: "Contato" },
  { key: "is_outsourced", filterValue: "outsourced", label: "Terceirizado", shortLabel: "Terceirizado" },
  { key: "is_seller", filterValue: "seller", label: "Vendedor", shortLabel: "Vendedor" },
  { key: "is_driver", filterValue: "driver", label: "Motorista", shortLabel: "Motorista" },
  { key: "is_carrier", filterValue: "carrier", label: "Transportadora", shortLabel: "Transportadora" },
  { key: "is_requester", filterValue: "requester", label: "Solicitante", shortLabel: "Solicitante" },
  { key: "is_user", filterValue: "user", label: "Usuário do Sistema", shortLabel: "Usuário" },
];

export function onlyDigits(raw: string | null | undefined): string {
  if (!raw) return "";
  return raw.replace(/\D+/g, "");
}

export function isValidCpf(raw: string | null | undefined): boolean {
  const digits = onlyDigits(raw);
  if (digits.length !== 11 || /^(\d)\1{10}$/.test(digits)) {
    return false;
  }
  let sum = 0;
  for (let i = 0; i < 9; i++) {
    sum += Number(digits[i]) * (10 - i);
  }
  const d1 = ((sum * 10) % 11) % 10;
  if (d1 !== Number(digits[9])) return false;

  sum = 0;
  for (let i = 0; i < 10; i++) {
    sum += Number(digits[i]) * (11 - i);
  }
  const d2 = ((sum * 10) % 11) % 10;
  return d2 === Number(digits[10]);
}

export function isValidCnpj(raw: string | null | undefined): boolean {
  const digits = onlyDigits(raw);
  if (digits.length !== 14 || /^(\d)\1{13}$/.test(digits)) {
    return false;
  }
  const w1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
  let sum = 0;
  for (let i = 0; i < 12; i++) {
    sum += Number(digits[i]) * w1[i];
  }
  let rem = sum % 11;
  const d1 = rem < 2 ? 0 : 11 - rem;
  if (d1 !== Number(digits[12])) return false;

  const w2 = [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2];
  sum = 0;
  for (let i = 0; i < 13; i++) {
    sum += Number(digits[i]) * w2[i];
  }
  rem = sum % 11;
  const d2 = rem < 2 ? 0 : 11 - rem;
  return d2 === Number(digits[13]);
}

export function isValidCpfCnpj(raw: string | null | undefined): boolean {
  const digits = onlyDigits(raw);
  if (digits.length === 11) return isValidCpf(digits);
  if (digits.length === 14) return isValidCnpj(digits);
  return false;
}

export function formatCpfCnpj(raw: string | null | undefined): string {
  const d = onlyDigits(raw);
  if (!d) return "—";
  if (d.length === 11) {
    return `${d.slice(0, 3)}.${d.slice(3, 6)}.${d.slice(6, 9)}-${d.slice(9, 11)}`;
  }
  if (d.length === 14) {
    return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12, 14)}`;
  }
  return raw || "—";
}

export function formatPhoneBr(raw: string | null | undefined): string {
  const d = onlyDigits(raw);
  if (!d) return "";
  const local = d.length >= 12 && d.startsWith("55") ? d.slice(2) : d;
  if (local.length === 11) {
    return `(${local.slice(0, 2)}) ${local.slice(2, 7)}-${local.slice(7, 11)}`;
  }
  if (local.length === 10) {
    return `(${local.slice(0, 2)}) ${local.slice(2, 6)}-${local.slice(6, 10)}`;
  }
  return raw || "";
}

export function normalizePersonNameUppercase(value: string | null | undefined): string {
  return normalizeUppercaseText(value);
}

export type PersonCredentialsCopyVariant = "employee" | "contact";
export type PersonCredentialsDetailLevel = "simple" | "expanded";

export type PersonCredentialsSource = Pick<
  PessoasPerson,
  | "name"
  | "ct_whatsapp_phone"
  | "ct_mobile_phone"
  | "ct_landline_phone"
  | "doc_num"
  | "pf_rg"
  | "mother_name"
>;

export function formatPersonCredentialsCopyText(
  person: PersonCredentialsSource,
  variant: PersonCredentialsCopyVariant,
  detailLevel: PersonCredentialsDetailLevel = "expanded"
): string {
  const header = variant === "employee" ? "*DADOS DO COLABORADOR:*" : "*DADOS DO CONTATO:*";
  const nameVal = normalizePersonNameUppercase(person.name);
  const rawPhone = (
    person.ct_whatsapp_phone ||
    person.ct_mobile_phone ||
    person.ct_landline_phone ||
    ""
  ).trim();
  const phoneVal = rawPhone ? formatPhoneBr(rawPhone) : "";
  const rawDoc = (person.doc_num || "").trim();
  // formatCpfCnpj retorna "—" quando vazio; manter vazio para credenciais
  const cpfVal = rawDoc ? formatCpfCnpj(rawDoc) : "";
  const rgVal = normalizeUppercaseText(person.pf_rg);
  const motherVal = normalizePersonNameUppercase(person.mother_name);

  const formatLine = (label: string, val: string): string => (val ? `${label} ${val}` : label);

  const lines = [
    header,
    formatLine("NOME:", nameVal),
    formatLine("TEL.:", phoneVal),
    formatLine("CPF:", cpfVal),
  ];

  if (detailLevel === "expanded") {
    lines.push(formatLine("RG:", rgVal));
    lines.push(formatLine("MÃE:", motherVal));
  }

  return lines.join("\n");
}

/** Campos que sairiam em branco no texto de `formatPersonCredentialsCopyText`. */
export function getMissingPersonCredentialLabels(
  person: PersonCredentialsSource,
  detailLevel: PersonCredentialsDetailLevel
): string[] {
  const phone = person.ct_whatsapp_phone || person.ct_mobile_phone || person.ct_landline_phone;
  const missing: string[] = [];
  if (!formatPhoneBr(phone)) missing.push("telefone");
  if (!onlyDigits(person.doc_num)) missing.push("CPF");
  if (detailLevel === "expanded") {
    if (!normalizeUppercaseText(person.pf_rg)) missing.push("RG");
    if (!normalizeUppercaseText(person.mother_name)) missing.push("nome da mãe");
  }
  return missing;
}

/** Abre o WhatsApp com o texto pronto, para a pessoa escolher a conversa. */
export function buildWhatsAppShareUrl(text: string): string {
  return `https://wa.me/?text=${encodeURIComponent(text)}`;
}

/** Busca por nome (sem acento nem caixa), telefone ou CPF (com ou sem pontuação). */
export function matchesNamePhoneOrDoc(person: PersonCredentialsSource, query: string): boolean {
  const text = normalizeSearchText(query);
  if (!text) return true;
  if (normalizeSearchText(person.name).includes(text)) return true;
  if (/[a-z]/.test(text)) return false;
  const digits = onlyDigits(text);
  if (!digits) return false;
  return [
    person.doc_num,
    person.ct_whatsapp_phone,
    person.ct_mobile_phone,
    person.ct_landline_phone,
  ].some((value) => onlyDigits(value).includes(digits));
}

/** Tipos da pessoa, como "Cliente" e "Colaborador"; ela pode ter mais de um. */
export function getPersonRoleLabels(person: PessoasPerson): string[] {
  return PERSON_ROLE_DEFINITIONS.filter((role) => person[role.key]).map((role) => role.shortLabel);
}

export const PERSON_STATUS_LABELS: Record<PessoasPerson["status"], string> = {
  active: "Ativo",
  inactive: "Inativo",
  blocked: "Bloqueado",
};

export function formatCollaboratorsContactBlocks(
  persons: PersonCredentialsSource[],
  detailLevel: PersonCredentialsDetailLevel = "simple"
): string {
  return persons
    .map((person) => formatPersonCredentialsCopyText(person, "employee", detailLevel))
    .join("\n\n");
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Fallback para ambientes sem permissão direta de clipboard
    }
  }
  if (typeof document === "undefined") return false;
  try {
    const textarea = document.createElement("textarea");
    textarea.value = text;
    textarea.setAttribute("readonly", "");
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    textarea.style.pointerEvents = "none";
    document.body.appendChild(textarea);
    textarea.focus();
    textarea.select();
    const ok = document.execCommand("copy");
    document.body.removeChild(textarea);
    return ok;
  } catch {
    return false;
  }
}

export function buildWhatsAppUrl(raw: string | null | undefined): string | null {
  const d = onlyDigits(raw);
  if (d.length < 10) return null;
  const full = d.startsWith("55") ? d : `55${d}`;
  return `https://wa.me/${full}`;
}

/** Link que abre o discador do aparelho. */
export function buildPhoneCallUrl(raw: string | null | undefined): string | null {
  const d = onlyDigits(raw);
  if (d.length < 8) return null;
  if (d.length === 10 || d.length === 11) return `tel:+55${d}`;
  return d.length >= 12 && d.startsWith("55") ? `tel:+${d}` : `tel:${d}`;
}

export function isoToBrDate(iso: string | null | undefined): string {
  if (!iso) return "";
  const clean = iso.slice(0, 10);
  const parts = clean.split("-");
  if (parts.length !== 3) return iso;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export function brToIsoDate(br: string | null | undefined): string | null {
  if (!br) return null;
  const trimmed = br.trim();
  if (/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) return trimmed;
  const parts = trimmed.split("/");
  if (parts.length !== 3) return null;
  const [dd, mm, yyyy] = parts;
  if (!dd || !mm || !yyyy || yyyy.length !== 4) return null;
  return `${yyyy}-${mm.padStart(2, "0")}-${dd.padStart(2, "0")}`;
}

export type PixKeyType = "cpf" | "cnpj" | "email" | "phone" | "random";
export type BankAccountType = "checking" | "savings" | "payment";

export interface PessoasFinancialAccount {
  id: string;
  workspace_id: string;
  person_id: string;
  label: string | null;
  pix_key_type: PixKeyType | null;
  pix_key: string | null;
  bank_code: string | null;
  bank_name: string | null;
  agency: string | null;
  account_number: string | null;
  account_type: BankAccountType | null;
  holder_name: string | null;
  holder_document: string | null;
  is_default: boolean;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

export interface PessoasFinancialAccountPayload {
  label?: string | null;
  pix_key_type?: PixKeyType | null;
  pix_key?: string | null;
  bank_code?: string | null;
  bank_name?: string | null;
  agency?: string | null;
  account_number?: string | null;
  account_type?: BankAccountType | null;
  holder_name?: string | null;
  holder_document?: string | null;
  is_default?: boolean;
  notes?: string | null;
}

export const PIX_KEY_TYPE_OPTIONS: { value: PixKeyType; label: string }[] = [
  { value: "cpf", label: "CPF" },
  { value: "cnpj", label: "CNPJ" },
  { value: "email", label: "E-mail" },
  { value: "phone", label: "Telefone / Celular" },
  { value: "random", label: "Chave Aleatória (EVP)" },
];

export const BANK_ACCOUNT_TYPE_OPTIONS: { value: BankAccountType; label: string }[] = [
  { value: "checking", label: "Conta Corrente" },
  { value: "savings", label: "Conta Poupança" },
  { value: "payment", label: "Conta de Pagamento" },
];

export async function listPersonFinancialAccounts(
  workspaceId: string,
  personId: string
): Promise<PessoasFinancialAccount[]> {
  const res = await AXIOS_INSTANCE.get<PessoasFinancialAccount[]>(
    `/api/v1/workspaces/${workspaceId}/pessoas/items/${personId}/financial-accounts`
  );
  return res.data || [];
}

export async function createPersonFinancialAccount(
  workspaceId: string,
  personId: string,
  payload: PessoasFinancialAccountPayload
): Promise<PessoasFinancialAccount> {
  const res = await AXIOS_INSTANCE.post<PessoasFinancialAccount>(
    `/api/v1/workspaces/${workspaceId}/pessoas/items/${personId}/financial-accounts`,
    payload
  );
  return res.data;
}

export async function updatePersonFinancialAccount(
  workspaceId: string,
  personId: string,
  accountId: string,
  payload: PessoasFinancialAccountPayload
): Promise<PessoasFinancialAccount> {
  const res = await AXIOS_INSTANCE.patch<PessoasFinancialAccount>(
    `/api/v1/workspaces/${workspaceId}/pessoas/items/${personId}/financial-accounts/${accountId}`,
    payload
  );
  return res.data;
}

export async function deletePersonFinancialAccount(
  workspaceId: string,
  personId: string,
  accountId: string
): Promise<void> {
  await AXIOS_INSTANCE.delete(
    `/api/v1/workspaces/${workspaceId}/pessoas/items/${personId}/financial-accounts/${accountId}`
  );
}
