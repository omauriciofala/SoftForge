import { AXIOS_INSTANCE } from "@/lib/api-client";

export type WebmailAccountType = "personal" | "shared";
export type WebmailSmtpSecurity = "starttls" | "ssl" | "none";
export type WebmailSendMode = "personal_smtp" | "shared_account";
export type WebmailThreadScope = "personal" | "shared" | "all";
export type WebmailContactDirection = "all" | "received" | "sent";

export type WebmailActionType =
  | "mark_read"
  | "mark_unread"
  | "star"
  | "unstar"
  | "archive"
  | "move"
  | "spam"
  | "not_spam"
  | "trash"
  | "delete_permanent";

export interface EmailAddressEntry {
  name?: string | null;
  email: string;
}

export interface WebmailSignatureRead {
  id: string;
  workspace_id: string;
  account_id: string | null;
  user_id: string | null;
  name: string;
  sender_label: string | null;
  html_body: string;
  text_body: string;
  is_default: boolean;
  created_at: string;
  updated_at: string;
}

export interface WebmailSignatureUpsert {
  account_id?: string | null;
  user_id?: string | null;
  name: string;
  sender_label?: string | null;
  html_body: string;
  text_body: string;
  is_default: boolean;
}

export interface WebmailAccountMemberInfo {
  user_id: string;
  full_name: string;
  email: string;
  can_send: boolean;
  can_manage: boolean;
}

export interface WebmailAccountSummary {
  id: string;
  workspace_id: string;
  domain_id: string | null;
  email_address: string;
  slug?: string;
  display_name: string;
  stalwart_account_id: string;
  account_type: WebmailAccountType;
  owner_user_id: string | null;
  person_id: string | null;
  aliases: string[];
  quota_bytes: number;
  used_quota_bytes: number;
  is_active: boolean;
  can_send: boolean;
  can_manage: boolean;
  unread_count: number;
  session_state: string | null;
  effective_signature: WebmailSignatureRead | null;
  members: WebmailAccountMemberInfo[];
}

export interface WebmailLocalSmtpPreset {
  from_email: string;
  smtp_host: string;
  smtp_port: number;
  security: WebmailSmtpSecurity;
  smtp_username: string;
}

export interface WebmailPersonalSmtpSummary {
  is_configured: boolean;
  is_enabled: boolean;
  from_email: string;
  allowed_from_emails?: string[];
  from_name: string | null;
  smtp_host: string | null;
  smtp_port: number;
  security: WebmailSmtpSecurity;
  smtp_username: string | null;
  last_tested_at: string | null;
  last_test_status: string | null;
  last_test_error: string | null;
}

export interface WebmailUserSmtpConfigRead {
  is_configured: boolean;
  is_enabled: boolean;
  from_email: string;
  allowed_from_emails?: string[];
  local_smtp_preset?: WebmailLocalSmtpPreset | null;
  from_name: string | null;
  smtp_host: string;
  smtp_port: number;
  security: WebmailSmtpSecurity;
  smtp_username: string;
  has_password: boolean;
  last_tested_at: string | null;
  last_test_status: string | null;
  last_test_error: string | null;
}

export interface WebmailUserSmtpConfigUpsert {
  from_email?: string | null;
  from_name?: string | null;
  smtp_host: string;
  smtp_port: number;
  security: WebmailSmtpSecurity;
  smtp_username: string;
  smtp_password?: string | null;
  is_enabled: boolean;
}

export interface WebmailUserSmtpTestRequest {
  send_test_email?: boolean;
  from_email?: string | null;
  from_name?: string | null;
  smtp_host?: string | null;
  smtp_port?: number | null;
  security?: WebmailSmtpSecurity | null;
  smtp_username?: string | null;
  smtp_password?: string | null;
}

export interface WebmailUserSmtpTestResponse {
  ok: boolean;
  status: string;
  message: string;
  tested_at: string;
}

export interface WebmailStateResponse {
  configured: boolean;
  total_unread: number;
  personal_unread?: number;
  shared_unread?: number;
  folder_unreads?: Record<string, number>;
  personal_accounts?: WebmailAccountSummary[];
  shared_accounts?: WebmailAccountSummary[];
  accounts: WebmailAccountSummary[];
  custom_mailboxes?: WebmailMailboxItem[];
  personal_smtp?: WebmailPersonalSmtpSummary | null;
}

export interface WebmailMailboxItem {
  id: string;
  slug?: string;
  account_id: string | null;
  account_slug?: string | null;
  account_email: string | null;
  name: string;
  role: string | null;
  parent_id: string | null;
  total_emails: number;
  unread_emails: number;
  total_threads: number;
  unread_threads: number;
  is_system: boolean;
}

export interface WebmailAttachmentItem {
  blob_id: string;
  part_id: string | null;
  name: string;
  content_type: string;
  size: number;
  cid: string | null;
  is_inline: boolean;
}

export interface WebmailThreadSummary {
  thread_id: string;
  latest_email_id: string;
  account_id: string;
  account_email: string;
  account_display_name: string;
  subject: string;
  preview: string;
  from_addresses: EmailAddressEntry[];
  to_addresses: EmailAddressEntry[];
  received_at: string | null;
  sent_at: string | null;
  is_unread: boolean;
  is_starred: boolean;
  has_attachment: boolean;
  message_count: number;
  mailbox_ids: string[];
  folder_roles?: string[];
  sender_person_id: string | null;
  sender_person_name: string | null;
  sender_person_slug?: string | null;
}

export interface WebmailThreadListResponse {
  items: WebmailThreadSummary[];
  total: number;
  has_more: boolean;
}

export interface WebmailContactItem {
  id: string;
  slug: string;
  name: string;
  profile_name: string | null;
  person_type: string;
  email: string;
  mobile_phone: string | null;
  whatsapp_phone: string | null;
  city: string | null;
  state: string | null;
  status: string;
}

export interface WebmailContactListResponse {
  items: WebmailContactItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface WebmailMessageDetail {
  id: string;
  thread_id: string;
  account_id: string;
  account_email: string;
  subject: string;
  from_addresses: EmailAddressEntry[];
  to_addresses: EmailAddressEntry[];
  cc_addresses: EmailAddressEntry[];
  bcc_addresses: EmailAddressEntry[];
  reply_to_addresses: EmailAddressEntry[];
  received_at: string | null;
  sent_at: string | null;
  is_unread: boolean;
  is_starred: boolean;
  is_draft: boolean;
  mailbox_ids: string[];
  html_body: string;
  text_body: string;
  attachments: WebmailAttachmentItem[];
  message_id_header: string[];
  references: string[];
  sender_person_id: string | null;
  sender_person_name: string | null;
  sender_person_slug?: string | null;
}

export interface WebmailThreadDetailResponse {
  thread_id: string;
  account_id: string;
  account_email: string;
  subject: string;
  messages: WebmailMessageDetail[];
}

export interface WebmailActionTarget {
  account_id: string;
  email_ids: string[];
  sender_emails?: string[];
}

export interface WebmailUploadedBlob {
  blob_id: string;
  name: string;
  content_type: string;
  size: number;
}

export interface WebmailSaveAttachmentResult {
  file_id: string;
  code: string | null;
  filename: string;
  content_type: string;
  file_size_bytes: number;
}

export interface WebmailDraftRequest {
  account_id: string;
  draft_email_id?: string | null;
  to: EmailAddressEntry[];
  cc: EmailAddressEntry[];
  bcc: EmailAddressEntry[];
  subject: string;
  html_body: string;
  text_body: string;
  in_reply_to: string[];
  references: string[];
  attachments: WebmailUploadedBlob[];
}

export interface WebmailSendRequest {
  send_mode?: WebmailSendMode;
  account_id?: string | null;
  from_email?: string | null;
  draft_email_id?: string | null;
  to: EmailAddressEntry[];
  cc: EmailAddressEntry[];
  bcc: EmailAddressEntry[];
  subject: string;
  html_body: string;
  text_body: string;
  in_reply_to: string[];
  references: string[];
  attachments: WebmailUploadedBlob[];
  storage_file_ids?: string[];
  append_signature?: boolean;
}

export interface WebmailSendResponse {
  email_id: string;
  submission_id: string;
  from_email: string;
}

export interface WebmailRecipientSuggestion {
  email: string;
  name: string;
  source: "pessoas" | "workspace_account";
  person_id: string | null;
}

export interface WebmailVacationResponse {
  account_id: string;
  is_enabled: boolean;
  from_date: string | null;
  to_date: string | null;
  subject: string | null;
  text_body: string | null;
  html_body: string | null;
}

export interface WebmailForwardingRule {
  account_id: string;
  is_enabled: boolean;
  forward_to: string[];
  keep_copy: boolean;
  skip_spam: boolean;
}

export interface WebmailDnsRecordItem {
  record_type: string;
  host: string;
  value: string;
  priority: number | null;
}

export interface WebmailDomainRead {
  id: string;
  workspace_id: string;
  domain_name: string;
  stalwart_domain_id: string | null;
  description: string | null;
  catch_all_address: string | null;
  dns_zone_cache: string | null;
  dns_records: WebmailDnsRecordItem[];
  is_active: boolean;
  created_at: string;
}

export interface WebmailAdminAccountCreate {
  domain_id?: string | null;
  local_part?: string | null;
  email_address?: string | null;
  display_name: string;
  password?: string | null;
  account_type: WebmailAccountType;
  owner_user_id?: string | null;
  person_id?: string | null;
  aliases: string[];
  quota_mb: number;
  member_user_ids: string[];
}

export interface WebmailAdminAccountUpdate {
  display_name?: string;
  password?: string | null;
  account_type?: WebmailAccountType;
  owner_user_id?: string | null;
  person_id?: string | null;
  aliases?: string[];
  quota_mb?: number;
  is_active?: boolean;
}

export interface WebmailAccountMemberAssignment {
  user_id: string;
  can_send: boolean;
  can_manage: boolean;
}

export interface WebmailSyncResponse {
  domains_synced: number;
  accounts_synced: number;
  domains: WebmailDomainRead[];
  accounts: WebmailAccountSummary[];
}

export function safeDecodeUriSegment(raw?: string | null): string {
  if (!raw) return "";
  try {
    return decodeURIComponent(raw).trim();
  } catch {
    return raw.trim();
  }
}

export function getAccountRouteRef(
  acc: Pick<WebmailAccountSummary, "id" | "slug">
): string {
  return (acc.slug || acc.id).trim();
}

export function getMailboxRouteRef(
  mb: Pick<WebmailMailboxItem, "id" | "slug">
): string {
  return (mb.slug || mb.id).trim();
}

export function matchesWebmailAccountRef(
  acc: Pick<WebmailAccountSummary, "id" | "slug">,
  rawRef?: string | null
): boolean {
  const normalized = safeDecodeUriSegment(rawRef).toLowerCase();
  if (!normalized) return false;
  return (
    acc.id.trim().toLowerCase() === normalized ||
    (acc.slug || "").trim().toLowerCase() === normalized
  );
}

export function matchesWebmailMailboxRef(
  mb: Pick<WebmailMailboxItem, "id" | "slug">,
  rawRef?: string | null
): boolean {
  const normalized = safeDecodeUriSegment(rawRef).toLowerCase();
  if (!normalized) return false;
  return (
    mb.id.trim().toLowerCase() === normalized ||
    (mb.slug || "").trim().toLowerCase() === normalized
  );
}

export const webmailKeys = {
  all: (workspaceId: string) => ["webmail", workspaceId] as const,
  state: (workspaceId: string) => ["webmail", workspaceId, "state"] as const,
  mailboxes: (workspaceId: string, accountId: string) =>
    ["webmail", workspaceId, "mailboxes", accountId] as const,
  threads: (
    workspaceId: string,
    params: {
      accountId: string;
      scope?: WebmailThreadScope;
      folder: string;
      q: string;
      unreadOnly: boolean;
      hasAttachment: boolean;
      limit?: number;
    }
  ) => ["webmail", workspaceId, "threads", params] as const,
  smtpConfig: (workspaceId: string) => ["webmail", workspaceId, "smtp-config"] as const,
  contacts: (
    workspaceId: string,
    params: { q?: string; personType?: string; limit?: number; offset?: number }
  ) => ["webmail", workspaceId, "contacts", params] as const,
  contact: (workspaceId: string, contactRef: string) =>
    ["webmail", workspaceId, "contact", contactRef] as const,
  contactThreads: (
    workspaceId: string,
    contactRef: string,
    params: {
      direction?: WebmailContactDirection;
      accountId?: string;
      q?: string;
      hasAttachment?: boolean;
      limit?: number;
      offset?: number;
    }
  ) => ["webmail", workspaceId, "contact-threads", contactRef, params] as const,
  thread: (workspaceId: string, accountId: string, threadId: string) =>
    ["webmail", workspaceId, "thread", accountId, threadId] as const,
  signatures: (workspaceId: string) => ["webmail", workspaceId, "signatures"] as const,
  vacation: (workspaceId: string, accountId: string) =>
    ["webmail", workspaceId, "vacation", accountId] as const,
  adminDomains: (workspaceId: string) => ["webmail", workspaceId, "admin-domains"] as const,
  adminAccounts: (workspaceId: string) => ["webmail", workspaceId, "admin-accounts"] as const,
};

function base(workspaceId: string): string {
  return `/api/v1/workspaces/${workspaceId}/webmail`;
}

export const webmailApi = {
  getState: async (workspaceId: string): Promise<WebmailStateResponse> => {
    const res = await AXIOS_INSTANCE.get<WebmailStateResponse>(`${base(workspaceId)}/state`);
    return res.data;
  },

  listMailboxes: async (
    workspaceId: string,
    accountId: string
  ): Promise<WebmailMailboxItem[]> => {
    const res = await AXIOS_INSTANCE.get<WebmailMailboxItem[]>(`${base(workspaceId)}/mailboxes`, {
      params: { account_id: accountId },
    });
    return res.data;
  },

  createMailbox: async (
    workspaceId: string,
    payload: { account_id: string; name: string; parent_id?: string | null }
  ): Promise<WebmailMailboxItem> => {
    const res = await AXIOS_INSTANCE.post<WebmailMailboxItem>(
      `${base(workspaceId)}/mailboxes`,
      payload
    );
    return res.data;
  },

  renameMailbox: async (
    workspaceId: string,
    accountId: string,
    mailboxId: string,
    name: string
  ): Promise<void> => {
    await AXIOS_INSTANCE.patch(
      `${base(workspaceId)}/mailboxes/${accountId}/${encodeURIComponent(mailboxId)}`,
      { name }
    );
  },

  deleteMailbox: async (
    workspaceId: string,
    accountId: string,
    mailboxId: string
  ): Promise<void> => {
    await AXIOS_INSTANCE.delete(
      `${base(workspaceId)}/mailboxes/${accountId}/${encodeURIComponent(mailboxId)}`
    );
  },

  listThreads: async (
    workspaceId: string,
    params: {
      accountId: string;
      scope?: WebmailThreadScope;
      folder: string;
      q?: string;
      unreadOnly?: boolean;
      hasAttachment?: boolean;
      limit?: number;
      offset?: number;
    }
  ): Promise<WebmailThreadListResponse> => {
    const res = await AXIOS_INSTANCE.get<WebmailThreadListResponse>(`${base(workspaceId)}/threads`, {
      params: {
        account_id: params.accountId,
        scope: params.scope || "personal",
        folder: params.folder,
        q: params.q || undefined,
        unread_only: params.unreadOnly || false,
        has_attachment: params.hasAttachment || false,
        limit: params.limit ?? 35,
        offset: params.offset ?? 0,
      },
    });
    return res.data;
  },

  getSmtpConfig: async (workspaceId: string): Promise<WebmailUserSmtpConfigRead> => {
    const res = await AXIOS_INSTANCE.get<WebmailUserSmtpConfigRead>(
      `${base(workspaceId)}/smtp-config`
    );
    return res.data;
  },

  upsertSmtpConfig: async (
    workspaceId: string,
    payload: WebmailUserSmtpConfigUpsert
  ): Promise<WebmailUserSmtpConfigRead> => {
    const res = await AXIOS_INSTANCE.put<WebmailUserSmtpConfigRead>(
      `${base(workspaceId)}/smtp-config`,
      payload
    );
    return res.data;
  },

  deleteSmtpConfig: async (workspaceId: string): Promise<void> => {
    await AXIOS_INSTANCE.delete(`${base(workspaceId)}/smtp-config`);
  },

  testSmtpConfig: async (
    workspaceId: string,
    payload: WebmailUserSmtpTestRequest
  ): Promise<WebmailUserSmtpTestResponse> => {
    const res = await AXIOS_INSTANCE.post<WebmailUserSmtpTestResponse>(
      `${base(workspaceId)}/smtp-config/test`,
      payload
    );
    return res.data;
  },

  getThread: async (
    workspaceId: string,
    accountId: string,
    threadId: string
  ): Promise<WebmailThreadDetailResponse> => {
    const res = await AXIOS_INSTANCE.get<WebmailThreadDetailResponse>(
      `${base(workspaceId)}/threads/${accountId}/${encodeURIComponent(threadId)}`
    );
    return res.data;
  },

  applyActions: async (
    workspaceId: string,
    payload: {
      action: WebmailActionType;
      targets: WebmailActionTarget[];
      target_mailbox_id?: string | null;
    }
  ): Promise<{ updated_count: number; action: WebmailActionType; allowlisted_senders?: string[] }> => {
    const res = await AXIOS_INSTANCE.post(`${base(workspaceId)}/messages/actions`, payload);
    return res.data;
  },

  uploadAttachment: async (
    workspaceId: string,
    accountId: string,
    file: File
  ): Promise<WebmailUploadedBlob> => {
    const fd = new FormData();
    fd.append("file", file);
    const res = await AXIOS_INSTANCE.post<WebmailUploadedBlob>(
      `${base(workspaceId)}/accounts/${accountId}/attachments/upload`,
      fd,
      { headers: { "Content-Type": "multipart/form-data" } }
    );
    return res.data;
  },

  attachFromStorage: async (
    workspaceId: string,
    accountId: string,
    fileId: string
  ): Promise<WebmailUploadedBlob> => {
    const res = await AXIOS_INSTANCE.post<WebmailUploadedBlob>(
      `${base(workspaceId)}/accounts/${accountId}/attachments/from-storage`,
      { file_id: fileId }
    );
    return res.data;
  },

  downloadAttachment: async (
    workspaceId: string,
    accountId: string,
    emailId: string,
    blobId: string,
    name: string,
    contentType: string
  ): Promise<Blob> => {
    const res = await AXIOS_INSTANCE.get<Blob>(
      `${base(workspaceId)}/accounts/${accountId}/messages/${encodeURIComponent(
        emailId
      )}/attachments/${encodeURIComponent(blobId)}/download`,
      {
        params: { name, content_type: contentType },
        responseType: "blob",
      }
    );
    return res.data;
  },

  saveAttachmentToStorage: async (
    workspaceId: string,
    accountId: string,
    emailId: string,
    blobId: string,
    params: {
      name: string;
      content_type: string;
      sender_email?: string | null;
      subject?: string | null;
    }
  ): Promise<WebmailSaveAttachmentResult> => {
    const res = await AXIOS_INSTANCE.post<WebmailSaveAttachmentResult>(
      `${base(workspaceId)}/accounts/${accountId}/messages/${encodeURIComponent(
        emailId
      )}/attachments/${encodeURIComponent(blobId)}/save-to-storage`,
      null,
      {
        params: {
          name: params.name,
          content_type: params.content_type,
          sender_email: params.sender_email || undefined,
          subject: params.subject || undefined,
        },
      }
    );
    return res.data;
  },

  saveDraft: async (
    workspaceId: string,
    payload: WebmailDraftRequest
  ): Promise<{ email_id: string; thread_id: string | null }> => {
    const res = await AXIOS_INSTANCE.post(`${base(workspaceId)}/drafts`, payload);
    return res.data;
  },

  sendEmail: async (
    workspaceId: string,
    payload: WebmailSendRequest
  ): Promise<WebmailSendResponse> => {
    const res = await AXIOS_INSTANCE.post<WebmailSendResponse>(
      `${base(workspaceId)}/send`,
      payload
    );
    return res.data;
  },

  autocompleteRecipients: async (
    workspaceId: string,
    q: string
  ): Promise<WebmailRecipientSuggestion[]> => {
    const res = await AXIOS_INSTANCE.get<WebmailRecipientSuggestion[]>(
      `${base(workspaceId)}/recipients/autocomplete`,
      { params: { q } }
    );
    return res.data;
  },

  listSignatures: async (workspaceId: string): Promise<WebmailSignatureRead[]> => {
    const res = await AXIOS_INSTANCE.get<WebmailSignatureRead[]>(
      `${base(workspaceId)}/signatures`
    );
    return res.data;
  },

  createSignature: async (
    workspaceId: string,
    payload: WebmailSignatureUpsert
  ): Promise<WebmailSignatureRead> => {
    const res = await AXIOS_INSTANCE.post<WebmailSignatureRead>(
      `${base(workspaceId)}/signatures`,
      payload
    );
    return res.data;
  },

  updateSignature: async (
    workspaceId: string,
    sigId: string,
    payload: WebmailSignatureUpsert
  ): Promise<WebmailSignatureRead> => {
    const res = await AXIOS_INSTANCE.put<WebmailSignatureRead>(
      `${base(workspaceId)}/signatures/${sigId}`,
      payload
    );
    return res.data;
  },

  deleteSignature: async (workspaceId: string, sigId: string): Promise<void> => {
    await AXIOS_INSTANCE.delete(`${base(workspaceId)}/signatures/${sigId}`);
  },

  getVacation: async (
    workspaceId: string,
    accountId: string
  ): Promise<WebmailVacationResponse> => {
    const res = await AXIOS_INSTANCE.get<WebmailVacationResponse>(
      `${base(workspaceId)}/accounts/${accountId}/vacation`
    );
    return res.data;
  },

  updateVacation: async (
    workspaceId: string,
    accountId: string,
    payload: {
      is_enabled: boolean;
      from_date?: string | null;
      to_date?: string | null;
      subject?: string | null;
      text_body?: string | null;
      html_body?: string | null;
    }
  ): Promise<WebmailVacationResponse> => {
    const res = await AXIOS_INSTANCE.put<WebmailVacationResponse>(
      `${base(workspaceId)}/accounts/${accountId}/vacation`,
      payload
    );
    return res.data;
  },

  adminSync: async (workspaceId: string): Promise<WebmailSyncResponse> => {
    const res = await AXIOS_INSTANCE.post<WebmailSyncResponse>(
      `${base(workspaceId)}/admin/sync`
    );
    return res.data;
  },

  adminListDomains: async (workspaceId: string): Promise<WebmailDomainRead[]> => {
    const res = await AXIOS_INSTANCE.get<WebmailDomainRead[]>(
      `${base(workspaceId)}/admin/domains`
    );
    return res.data;
  },

  adminCreateDomain: async (
    workspaceId: string,
    payload: { domain_name: string; description?: string | null }
  ): Promise<WebmailDomainRead> => {
    const res = await AXIOS_INSTANCE.post<WebmailDomainRead>(
      `${base(workspaceId)}/admin/domains`,
      payload
    );
    return res.data;
  },

  adminRefreshDomainDns: async (
    workspaceId: string,
    domainId: string
  ): Promise<WebmailDomainRead> => {
    const res = await AXIOS_INSTANCE.post<WebmailDomainRead>(
      `${base(workspaceId)}/admin/domains/${domainId}/refresh-dns`
    );
    return res.data;
  },

  adminUpdateDomainCatchAll: async (
    workspaceId: string,
    domainId: string,
    catchAllAddress: string | null
  ): Promise<WebmailDomainRead> => {
    const res = await AXIOS_INSTANCE.put<WebmailDomainRead>(
      `${base(workspaceId)}/admin/domains/${domainId}/catch-all`,
      { catch_all_address: catchAllAddress }
    );
    return res.data;
  },

  getForwarding: async (
    workspaceId: string,
    accountId: string
  ): Promise<WebmailForwardingRule> => {
    const res = await AXIOS_INSTANCE.get<WebmailForwardingRule>(
      `${base(workspaceId)}/accounts/${accountId}/forwarding`
    );
    return res.data;
  },

  updateForwarding: async (
    workspaceId: string,
    accountId: string,
    payload: {
      is_enabled: boolean;
      forward_to: string[];
      keep_copy: boolean;
      skip_spam: boolean;
    }
  ): Promise<WebmailForwardingRule> => {
    const res = await AXIOS_INSTANCE.put<WebmailForwardingRule>(
      `${base(workspaceId)}/accounts/${accountId}/forwarding`,
      payload
    );
    return res.data;
  },

  adminListAccounts: async (workspaceId: string): Promise<WebmailAccountSummary[]> => {
    const res = await AXIOS_INSTANCE.get<WebmailAccountSummary[]>(
      `${base(workspaceId)}/admin/accounts`
    );
    return res.data;
  },

  adminCreateAccount: async (
    workspaceId: string,
    payload: WebmailAdminAccountCreate
  ): Promise<WebmailAccountSummary> => {
    const res = await AXIOS_INSTANCE.post<WebmailAccountSummary>(
      `${base(workspaceId)}/admin/accounts`,
      payload
    );
    return res.data;
  },

  adminUpdateAccount: async (
    workspaceId: string,
    accountId: string,
    payload: WebmailAdminAccountUpdate
  ): Promise<WebmailAccountSummary> => {
    const res = await AXIOS_INSTANCE.put<WebmailAccountSummary>(
      `${base(workspaceId)}/admin/accounts/${accountId}`,
      payload
    );
    return res.data;
  },

  adminReplaceMembers: async (
    workspaceId: string,
    accountId: string,
    members: WebmailAccountMemberAssignment[]
  ): Promise<WebmailAccountSummary> => {
    const res = await AXIOS_INSTANCE.put<WebmailAccountSummary>(
      `${base(workspaceId)}/admin/accounts/${accountId}/members`,
      { members }
    );
    return res.data;
  },

  listContacts: async (
    workspaceId: string,
    params: { q?: string; personType?: string; limit?: number; offset?: number } = {}
  ): Promise<WebmailContactListResponse> => {
    const res = await AXIOS_INSTANCE.get<WebmailContactListResponse>(
      `${base(workspaceId)}/contacts`,
      {
        params: {
          q: params.q || undefined,
          person_type: params.personType || undefined,
          limit: params.limit ?? 25,
          offset: params.offset ?? 0,
        },
      }
    );
    return res.data;
  },

  getContact: async (
    workspaceId: string,
    contactRef: string
  ): Promise<WebmailContactItem> => {
    const res = await AXIOS_INSTANCE.get<WebmailContactItem>(
      `${base(workspaceId)}/contacts/${encodeURIComponent(contactRef)}`
    );
    return res.data;
  },

  listContactThreads: async (
    workspaceId: string,
    contactRef: string,
    params: {
      direction?: WebmailContactDirection;
      accountId?: string;
      q?: string;
      hasAttachment?: boolean;
      limit?: number;
      offset?: number;
    } = {}
  ): Promise<WebmailThreadListResponse> => {
    const res = await AXIOS_INSTANCE.get<WebmailThreadListResponse>(
      `${base(workspaceId)}/contacts/${encodeURIComponent(contactRef)}/threads`,
      {
        params: {
          direction: params.direction ?? "all",
          account_id: params.accountId ?? "all",
          q: params.q || undefined,
          has_attachment: params.hasAttachment ?? false,
          limit: params.limit ?? 35,
          offset: params.offset ?? 0,
        },
      }
    );
    return res.data;
  },
};
