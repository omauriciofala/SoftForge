export interface StorageFilePersonLinkInput {
  person_id: string;
  role_label?: string | null;
  expires_at?: string | null;
  notes?: string | null;
}

export interface StorageFilePersonLinkItem {
  id: string;
  file_id: string;
  person_id: string;
  person_code?: number | null;
  person_name: string;
  person_profile_name?: string | null;
  person_type?: string | null;
  person_doc_num?: string | null;
  role_label?: string | null;
  expires_at?: string | null;
  notes?: string | null;
  created_at: string;
}

export const PERSON_DOCUMENT_ROLE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "Titular", label: "Titular do Documento" },
  { value: "Contratante", label: "Contratante" },
  { value: "Contratada", label: "Contratada / Prestador" },
  { value: "Representante / Sócio", label: "Representante Legal / Sócio" },
  { value: "Testemunha / Fiador", label: "Testemunha / Fiador" },
  { value: "Colaborador", label: "Colaborador / Funcionário" },
  { value: "Outro", label: "Outro Vínculo" },
];

export interface StorageFileModuleLinkItem {
  id: string;
  file_id: string;
  module_key: string;
  module_label: string;
  context_group: string;
  context_group_label: string;
  context_id: string;
  context_label?: string | null;
  target_route?: string | null;
  external_ref?: string | null;
  sender_name?: string | null;
  caption?: string | null;
  occurred_at?: string | null;
  created_at?: string | null;
}

export interface StoredFileItem {
  id: string;
  code?: string;
  workspace_id?: string | null;
  uploaded_by_user_id: string;
  uploaded_by_name?: string | null;
  folder_id?: string | null;
  scope?: "personal" | "shared" | "module" | string;
  filename: string;
  content_type: string;
  file_size_bytes: number;
  storage_backend: string;
  is_public: boolean;
  entity_type?: string | null;
  entity_id?: string | null;
  category?: string | null;
  description?: string | null;
  tags: string[];
  linked_persons?: StorageFilePersonLinkItem[];
  module_links?: StorageFileModuleLinkItem[];
  is_protected_vault?: boolean;
  storage_tier?: "local" | "synced" | "cloud_only" | string;
  cloud_provider?: string | null;
  cloud_remote_path?: string | null;
  cloud_synced_at?: string | null;
  offloaded_at?: string | null;
  last_accessed_at?: string | null;
  pin_local?: boolean;
  cloud_sync_error?: string | null;
  active_links_count?: number;
  metadata_json: Record<string, unknown>;
  checksum_sha256?: string | null;
  width?: number | null;
  height?: number | null;
  is_trashed?: boolean;
  trashed_at?: string | null;
  is_text_editable?: boolean;
  is_spreadsheet_previewable?: boolean;
  host_file_path?: string | null;
  download_url: string;
  thumbnail_url?: string | null;
  created_at: string;
  updated_at?: string | null;
}

export interface StoredFileListPayload {
  items: StoredFileItem[];
  total: number;
  total_bytes?: number;
}

export interface FolderEffectivePermissions {
  can_view: boolean;
  can_upload: boolean;
  can_edit: boolean;
  can_delete: boolean;
  can_share: boolean;
  can_manage_acl: boolean;
}

export interface FolderAclGrant {
  can_view?: boolean;
  can_upload?: boolean;
  can_edit?: boolean;
  can_delete?: boolean;
  can_share?: boolean;
}

export interface FolderAclRules {
  inherit?: boolean;
  roles?: Record<string, FolderAclGrant>;
  users?: Record<string, FolderAclGrant>;
}

export interface StorageFolderItem {
  id: string;
  workspace_id: string;
  parent_id?: string | null;
  scope: "personal" | "shared" | string;
  owner_user_id: string;
  owner_name?: string | null;
  name: string;
  slug?: string;
  color?: string | null;
  description?: string | null;
  acl_rules: FolderAclRules;
  is_trashed: boolean;
  trashed_at?: string | null;
  subfolders_count: number;
  files_count: number;
  total_bytes: number;
  effective_permissions: FolderEffectivePermissions;
  created_at: string;
  updated_at?: string | null;
}

export interface StorageBreadcrumbItem {
  id: string;
  name: string;
  slug?: string;
  scope: string;
}

export interface StorageFolderTreeNode {
  id: string;
  parent_id?: string | null;
  scope: string;
  name: string;
  slug?: string;
  color?: string | null;
  description?: string | null;
  acl_rules?: FolderAclRules;
  effective_permissions?: FolderEffectivePermissions;
  files_count: number;
  subfolders_count: number;
}

export interface StorageModuleContextItem {
  context_group: string;
  context_group_label: string;
  context_id: string;
  context_label: string;
  target_route?: string | null;
  files_count: number;
  total_bytes: number;
  last_activity_at?: string | null;
}

export interface StorageModuleGroupSummary {
  context_group: string;
  context_group_label: string;
  files_count: number;
  total_bytes: number;
  items: StorageModuleContextItem[];
}

export interface StorageModuleBucketSummary {
  module_key: string;
  module_slug?: string;
  module_label: string;
  files_count: number;
  total_bytes: number;
  groups?: StorageModuleGroupSummary[];
}

export interface StorageExplorerStats {
  personal_bytes: number;
  shared_bytes: number;
  module_bytes: number;
  trash_bytes: number;
  personal_files_count?: number;
  shared_files_count?: number;
  module_files_count?: number;
  trash_files_count?: number;
  personal_folders_count?: number;
  shared_folders_count?: number;
  total_files: number;
  total_folders: number;
  active_shares: number;
  host_repository_path?: string;
  workspace_repository_path?: string;
  local_only_count?: number;
  local_only_bytes?: number;
  synced_count?: number;
  synced_bytes?: number;
  cloud_only_count?: number;
  cloud_only_bytes?: number;
  pinned_count?: number;
  saved_local_bytes?: number;
  retention_days?: number;
  cloud_enabled?: boolean;
  last_sync_run_at?: string | null;
  last_offload_run_at?: string | null;
}

export interface StorageCloudPolicyItem {
  workspace_id: string;
  enabled: boolean;
  provider: string;
  remote_base?: string | null;
  effective_remote_base: string;
  retention_days: number;
  auto_sync_enabled: boolean;
  auto_offload_enabled: boolean;
  last_sync_run_at?: string | null;
  last_offload_run_at?: string | null;
  last_run_summary_json: Record<string, unknown>;
}

export interface StorageCloudPolicyUpdatePayload {
  enabled?: boolean;
  remote_base?: string | null;
  retention_days?: number;
  auto_sync_enabled?: boolean;
  auto_offload_enabled?: boolean;
}

export interface StorageCloudStatusResponse {
  cloud_enabled: boolean;
  driver_online: boolean;
  driver_message: string;
  policy: StorageCloudPolicyItem;
  local_only_count: number;
  local_only_bytes: number;
  synced_count: number;
  synced_bytes: number;
  cloud_only_count: number;
  cloud_only_bytes: number;
  pinned_count: number;
  saved_local_bytes: number;
  eligible_offload_count: number;
  eligible_offload_bytes: number;
  legacy_layout_count: number;
}

export interface StorageCloudActionSummary {
  action: string;
  dry_run: boolean;
  processed: number;
  succeeded: number;
  skipped: number;
  failed: number;
  bytes_freed: number;
  errors: string[];
  message: string;
}

export interface StorageExplorerResponse {
  scope: string;
  current_folder?: StorageFolderItem | null;
  breadcrumbs: StorageBreadcrumbItem[];
  effective_permissions: FolderEffectivePermissions;
  folder_tree: StorageFolderTreeNode[];
  folders: StorageFolderItem[];
  files: StoredFileItem[];
  module_buckets: StorageModuleBucketSummary[];
  stats: StorageExplorerStats;
}

export interface StorageShareLinkItem {
  id: string;
  workspace_id: string;
  token: string;
  share_url: string;
  file_id?: string | null;
  folder_id?: string | null;
  target_name: string;
  target_type: "file" | "folder";
  title?: string | null;
  has_password: boolean;
  expires_at?: string | null;
  max_downloads?: number | null;
  download_count: number;
  is_active: boolean;
  is_expired: boolean;
  created_by_name?: string | null;
  created_at: string;
}

export interface StorageTextFileContentResponse {
  file_id: string;
  code?: string;
  filename: string;
  content_type: string;
  file_size_bytes: number;
  content: string;
  host_file_path?: string | null;
  updated_at?: string | null;
}

export interface StorageSpreadsheetSheetPreview {
  name: string;
  total_rows: number;
  total_cols: number;
  truncated: boolean;
  rows: string[][];
}

export interface StorageSpreadsheetPreviewResponse {
  file_id: string;
  code?: string;
  filename: string;
  content_type: string;
  file_size_bytes: number;
  max_rows_per_sheet: number;
  sheets: StorageSpreadsheetSheetPreview[];
  host_file_path?: string | null;
  updated_at?: string | null;
}

export function isSpreadsheetFile(
  filename?: string | null,
  contentType?: string | null,
  isSpreadsheetFlag?: boolean
): boolean {
  if (isSpreadsheetFlag) return true;
  const name = (filename || "").toLowerCase().trim();
  if (
    name.endsWith(".xlsx") ||
    name.endsWith(".xlsm") ||
    name.endsWith(".ods") ||
    name.endsWith(".xls")
  ) {
    return true;
  }
  const ct = (contentType || "").toLowerCase();
  return (
    ct.includes("spreadsheetml") ||
    ct.includes("ms-excel") ||
    ct.includes("opendocument.spreadsheet")
  );
}

export function toExcelColumnLabel(colIndex: number): string {
  let n = colIndex + 1;
  let label = "";
  while (n > 0) {
    const rem = (n - 1) % 26;
    label = String.fromCharCode(65 + rem) + label;
    n = Math.floor((n - 1) / 26);
  }
  return label || "A";
}

export function getFileCode(file: { id: string; code?: string | null }): string {
  if (file.code && file.code.trim()) {
    return file.code.trim().toUpperCase();
  }
  return `ARQ-${file.id.replace(/-/g, "").slice(0, 4).toUpperCase()}`;
}

export interface FileAgentReferenceInput {
  id: string;
  code?: string | null;
  filename?: string | null;
  name?: string | null;
  download_url?: string | null;
  host_file_path?: string | null;
  host_path?: string | null;
}

export function formatFileAgentReference(file: FileAgentReferenceInput): string {
  const code = getFileCode(file);
  const displayName = (file.filename || file.name || "").trim();
  const origin =
    typeof window !== "undefined" && window.location?.origin
      ? window.location.origin
      : "";
  const rawUrl = (file.download_url || "").trim();
  const fullUrl = rawUrl
    ? rawUrl.startsWith("http://") || rawUrl.startsWith("https://")
      ? rawUrl
      : `${origin}${rawUrl.startsWith("/") ? "" : "/"}${rawUrl}`
    : origin && file.id && !file.id.includes("/")
      ? `${origin}/api/v1/storage/files/${file.id}/download`
      : "";
  const hostPath = (
    file.host_file_path ||
    file.host_path ||
    (file.id && file.id.includes("/") ? `/var/repo/${file.id.replace(/^\/+/, "")}` : "")
  ).trim();

  const lines: string[] = [
    displayName ? `Código: ${code} (${displayName})` : `Código: ${code}`,
  ];
  if (fullUrl) {
    lines.push(`Link: ${fullUrl}`);
  }
  if (hostPath) {
    lines.push(`Caminho: ${hostPath}`);
  }
  return lines.join("\n");
}

export function withAuthMediaUrl(url?: string | null): string {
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

export function formatFileSize(bytes: number): string {
  if (!bytes || bytes < 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function isImageContentType(contentType?: string | null): boolean {
  return Boolean(contentType && contentType.toLowerCase().startsWith("image/"));
}

export function isoDateToBr(iso?: string | null): string {
  if (!iso) return "";
  const clean = iso.slice(0, 10);
  const parts = clean.split("-");
  if (parts.length !== 3) return iso;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export function brDateToIso(br?: string | null): string | null {
  if (!br) return null;
  const trimmed = br.trim();
  if (!trimmed) return null;
  if (/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) return trimmed;
  const parts = trimmed.split("/");
  if (parts.length !== 3) return null;
  const [dd, mm, yyyy] = parts;
  if (!dd || !mm || !yyyy || yyyy.length !== 4) return null;
  return `${yyyy}-${mm.padStart(2, "0")}-${dd.padStart(2, "0")}`;
}

export interface StorageRepoBreadcrumbItem {
  name: string;
  path: string;
}

export interface StorageRepoTreeNode {
  name: string;
  path: string;
  parent_path?: string | null;
  subfolders_count: number;
  files_count: number;
  is_symlink: boolean;
}

export interface StorageRepoFolderItem {
  name: string;
  path: string;
  parent_path?: string | null;
  host_path: string;
  subfolders_count: number;
  files_count: number;
  total_bytes: number;
  is_symlink: boolean;
  updated_at?: string | null;
}

export interface StorageRepoFileItem {
  code: string;
  name: string;
  path: string;
  parent_path: string;
  host_path: string;
  content_type: string;
  file_size_bytes: number;
  is_text_editable: boolean;
  is_spreadsheet_previewable: boolean;
  download_url: string;
  updated_at?: string | null;
}

export interface StorageRepoStats {
  root_path: string;
  top_folders_count: number;
  current_folders_count: number;
  current_files_count: number;
  current_total_bytes: number;
}

export interface StorageRepoExplorerResponse {
  root_path: string;
  current_path: string;
  current_name: string;
  breadcrumbs: StorageRepoBreadcrumbItem[];
  effective_permissions: FolderEffectivePermissions;
  folder_tree: StorageRepoTreeNode[];
  folders: StorageRepoFolderItem[];
  files: StorageRepoFileItem[];
  stats: StorageRepoStats;
}

export interface StorageRepoTextResponse {
  code: string;
  name: string;
  path: string;
  host_path: string;
  content_type: string;
  file_size_bytes: number;
  content: string;
  updated_at?: string | null;
}


