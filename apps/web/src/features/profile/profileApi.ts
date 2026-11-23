import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface MyPersonAddress {
  person_id: string;
  person_code: number;
  person_name: string;
  workspace_id: string;
  can_open_in_pessoas: boolean;
  addr_postcode: string | null;
  addr_street: string | null;
  addr_number: string | null;
  addr_complement: string | null;
  addr_neighborhood: string | null;
  addr_city: string | null;
  addr_state: string | null;
  addr_ibge_code: string | null;
}

export interface MyPersonAddressUpdatePayload {
  addr_postcode?: string | null;
  addr_street?: string | null;
  addr_number?: string | null;
  addr_complement?: string | null;
  addr_neighborhood?: string | null;
  addr_city?: string | null;
  addr_state?: string | null;
  addr_ibge_code?: string | null;
}

export interface BrasilApiCepResult {
  cep?: string | null;
  street?: string | null;
  neighborhood?: string | null;
  city?: string | null;
  state?: string | null;
}

export interface UserSecuritySummary {
  email: string;
  has_password: boolean;
  oauth_providers: string[];
  active_sessions_count: number;
}

export interface RevokeOtherSessionsResult {
  revoked_count: number;
  active_sessions_count: number;
  message: string;
}

export const profileKeys = {
  all: ["profile"] as const,
  address: (workspaceId: string) => [...profileKeys.all, "address", workspaceId] as const,
  security: () => [...profileKeys.all, "security"] as const,
};

export async function getMyAddress(workspaceId: string): Promise<MyPersonAddress> {
  const res = await AXIOS_INSTANCE.get<MyPersonAddress>(
    `/api/v1/workspaces/${workspaceId}/pessoas/me/address`
  );
  return res.data;
}

export async function updateMyAddress(
  workspaceId: string,
  payload: MyPersonAddressUpdatePayload
): Promise<MyPersonAddress> {
  const res = await AXIOS_INSTANCE.patch<MyPersonAddress>(
    `/api/v1/workspaces/${workspaceId}/pessoas/me/address`,
    payload
  );
  return res.data;
}

export async function lookupCep(cepDigits: string): Promise<BrasilApiCepResult> {
  const res = await AXIOS_INSTANCE.get<BrasilApiCepResult>(
    `/api/v1/brasilapi/cep/${cepDigits}`
  );
  return res.data;
}

export async function getMySecurity(): Promise<UserSecuritySummary> {
  const res = await AXIOS_INSTANCE.get<UserSecuritySummary>("/api/v1/auth/me/security");
  return res.data;
}

export async function revokeOtherSessions(
  refreshToken?: string | null
): Promise<RevokeOtherSessionsResult> {
  const storedToken =
    refreshToken !== undefined
      ? refreshToken
      : typeof localStorage !== "undefined"
        ? localStorage.getItem("softforge_refresh_token")
        : null;
  const body = storedToken ? { refresh_token: storedToken } : {};
  const res = await AXIOS_INSTANCE.post<RevokeOtherSessionsResult>(
    "/api/v1/auth/me/sessions/revoke-others",
    body
  );
  return res.data;
}
