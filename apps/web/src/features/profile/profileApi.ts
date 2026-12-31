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

export interface OAuthLinkedAccount {
  provider: string;
  provider_email?: string | null;
  linked_at?: string | null;
}

export interface OAuthAuthorizeResponse {
  authorization_url: string;
  state: string;
  provider: string;
}

export interface OAuthTransferPreview {
  provider: string;
  provider_email: string;
  from_email: string;
  to_email: string;
  can_transfer: boolean;
}

export interface UserSecuritySummary {
  email: string;
  has_password: boolean;
  oauth_providers: string[];
  oauth_accounts?: OAuthLinkedAccount[];
  google_oauth_configured?: boolean;
  active_sessions_count: number;
}

export interface RevokeOtherSessionsResult {
  revoked_count: number;
  active_sessions_count: number;
  message: string;
}

export interface ProfileFeedAuthor {
  id: string;
  full_name: string;
  email: string;
  avatar_url: string | null;
  job_title: string | null;
  department: string | null;
  bio: string | null;
}

export interface ProfileFeedAttachment {
  id?: string;
  storage_file_id: string;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  file_url: string;
  sort_order?: number;
}

export interface ProfileFeedComment {
  id: string;
  post_id: string;
  content: string;
  author: ProfileFeedAuthor;
  can_delete: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProfileFeedPost {
  id: string;
  workspace_id: string;
  author: ProfileFeedAuthor;
  content: string;
  visibility: "workspace" | "private";
  attachments: ProfileFeedAttachment[];
  likes_count: number;
  liked_by_me: boolean;
  comments_count: number;
  comments: ProfileFeedComment[];
  can_edit: boolean;
  can_delete: boolean;
  created_at: string;
  updated_at: string;
}

export interface ProfileFeedActivity {
  id: string;
  action: string;
  action_label: string;
  resource_type: string;
  resource_id: string | null;
  created_at: string;
}

export interface ProfileFeedEntry {
  kind: "post" | "activity";
  id: string;
  created_at: string;
  post: ProfileFeedPost | null;
  activity: ProfileFeedActivity | null;
}

export interface ProfileFeedResponse {
  items: ProfileFeedEntry[];
  total: number;
  total_posts: number;
  total_activities: number;
  page: number;
  page_size: number;
  target_user: ProfileFeedAuthor;
}

export interface ProfileFeedLikeToggleResponse {
  post_id: string;
  liked: boolean;
  likes_count: number;
}

export type ProfileFeedSource = "all" | "posts" | "activity";

export function withProfileAuthMediaUrl(url?: string | null): string {
  if (!url) return "";
  const trimmed = url.trim();
  if (!trimmed) return "";
  const lower = trimmed.toLowerCase();
  if (lower.startsWith("javascript:") || lower.startsWith("vbscript:")) {
    return "";
  }
  if (lower.startsWith("data:") || lower.startsWith("blob:")) {
    return trimmed;
  }
  if (typeof window === "undefined") return trimmed;
  let isLocalApi = trimmed.startsWith("/api/") && !trimmed.startsWith("//");
  if (!isLocalApi && (lower.startsWith("http://") || lower.startsWith("https://"))) {
    try {
      const parsed = new URL(trimmed);
      if (parsed.origin === window.location.origin && parsed.pathname.startsWith("/api/")) {
        isLocalApi = true;
      }
    } catch {
      return trimmed;
    }
  }
  if (!isLocalApi || trimmed.includes("token=")) {
    return trimmed;
  }
  const token = window.localStorage.getItem("softforge_access_token");
  if (!token) return trimmed;
  const separator = trimmed.includes("?") ? "&" : "?";
  return `${trimmed}${separator}token=${encodeURIComponent(token)}`;
}

export const profileKeys = {
  all: ["profile"] as const,
  address: (workspaceId: string) => [...profileKeys.all, "address", workspaceId] as const,
  security: () => [...profileKeys.all, "security"] as const,
  feed: (workspaceId: string, source: ProfileFeedSource = "all", userId?: string) =>
    [...profileKeys.all, "feed", workspaceId, source, userId || "me"] as const,
};

export async function listProfileFeed(
  workspaceId: string,
  params?: {
    source?: ProfileFeedSource;
    userId?: string;
    page?: number;
    pageSize?: number;
  }
): Promise<ProfileFeedResponse> {
  const res = await AXIOS_INSTANCE.get<ProfileFeedResponse>(
    `/api/v1/workspaces/${workspaceId}/profile/feed`,
    {
      params: {
        source: params?.source ?? "all",
        user_id: params?.userId,
        page: params?.page ?? 1,
        page_size: params?.pageSize ?? 20,
      },
    }
  );
  return res.data;
}

export async function uploadFeedAttachment(
  workspaceId: string,
  file: File
): Promise<ProfileFeedAttachment> {
  const formData = new FormData();
  formData.append("file", file);
  const res = await AXIOS_INSTANCE.post<ProfileFeedAttachment>(
    `/api/v1/workspaces/${workspaceId}/profile/feed/attachments`,
    formData,
    { headers: { "Content-Type": "multipart/form-data" } }
  );
  return res.data;
}

export async function createFeedPost(
  workspaceId: string,
  payload: {
    content: string;
    visibility: "workspace" | "private";
    attachment_file_ids: string[];
  }
): Promise<ProfileFeedPost> {
  const res = await AXIOS_INSTANCE.post<ProfileFeedPost>(
    `/api/v1/workspaces/${workspaceId}/profile/feed/posts`,
    payload
  );
  return res.data;
}

export async function updateFeedPost(
  workspaceId: string,
  postId: string,
  payload: {
    content?: string;
    visibility?: "workspace" | "private";
  }
): Promise<ProfileFeedPost> {
  const res = await AXIOS_INSTANCE.patch<ProfileFeedPost>(
    `/api/v1/workspaces/${workspaceId}/profile/feed/posts/${postId}`,
    payload
  );
  return res.data;
}

export async function deleteFeedPost(workspaceId: string, postId: string): Promise<void> {
  await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${workspaceId}/profile/feed/posts/${postId}`);
}

export async function toggleFeedPostLike(
  workspaceId: string,
  postId: string
): Promise<ProfileFeedLikeToggleResponse> {
  const res = await AXIOS_INSTANCE.post<ProfileFeedLikeToggleResponse>(
    `/api/v1/workspaces/${workspaceId}/profile/feed/posts/${postId}/like`
  );
  return res.data;
}

export async function createFeedComment(
  workspaceId: string,
  postId: string,
  content: string
): Promise<ProfileFeedComment> {
  const res = await AXIOS_INSTANCE.post<ProfileFeedComment>(
    `/api/v1/workspaces/${workspaceId}/profile/feed/posts/${postId}/comments`,
    { content }
  );
  return res.data;
}

export async function deleteFeedComment(
  workspaceId: string,
  postId: string,
  commentId: string
): Promise<void> {
  await AXIOS_INSTANCE.delete(
    `/api/v1/workspaces/${workspaceId}/profile/feed/posts/${postId}/comments/${commentId}`
  );
}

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

export async function authorizeLinkOAuthAccount(
  provider: "google" | "github",
  returnTo = "/conta/seguranca"
): Promise<OAuthAuthorizeResponse> {
  const res = await AXIOS_INSTANCE.get<OAuthAuthorizeResponse>(
    `/api/v1/auth/me/oauth/${provider}/authorize`,
    {
      params: {
        return_to: returnTo,
        response_mode: "redirect",
      },
    }
  );
  return res.data;
}

export async function previewOAuthTransfer(ticket: string): Promise<OAuthTransferPreview> {
  const res = await AXIOS_INSTANCE.post<OAuthTransferPreview>(
    "/api/v1/auth/me/oauth/transfer/preview",
    { ticket }
  );
  return res.data;
}

export async function confirmOAuthTransfer(ticket: string): Promise<UserSecuritySummary> {
  const res = await AXIOS_INSTANCE.post<UserSecuritySummary>(
    "/api/v1/auth/me/oauth/transfer",
    { ticket }
  );
  return res.data;
}

export async function unlinkOAuthAccount(
  provider: "google" | "github"
): Promise<UserSecuritySummary> {
  const res = await AXIOS_INSTANCE.delete<UserSecuritySummary>(
    `/api/v1/auth/me/oauth/${provider}`
  );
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
