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
  metadata_json: Record<string, unknown>;
  checksum_sha256?: string | null;
  width?: number | null;
  height?: number | null;
  is_trashed?: boolean;
  trashed_at?: string | null;
  is_text_editable?: boolean;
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
  scope: string;
}

export interface StorageFolderTreeNode {
  id: string;
  parent_id?: string | null;
  scope: string;
  name: string;
  color?: string | null;
  description?: string | null;
  acl_rules?: FolderAclRules;
  effective_permissions?: FolderEffectivePermissions;
  files_count: number;
  subfolders_count: number;
}

export interface StorageModuleBucketSummary {
  module_key: string;
  module_label: string;
  files_count: number;
  total_bytes: number;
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

export function getFileCode(file: { id: string; code?: string | null }): string {
  if (file.code && file.code.trim()) {
    return file.code.trim().toUpperCase();
  }
  return `ARQ-${file.id.replace(/-/g, "").slice(0, 4).toUpperCase()}`;
}

export function withAuthMediaUrl(url?: string | null): string {
  if (!url) return "";
  if (typeof window === "undefined") return url;
  const token = window.localStorage.getItem("softforge_access_token");
  if (!token) return url;
  const separator = url.includes("?") ? "&" : "?";
  return `${url}${separator}token=${encodeURIComponent(token)}`;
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
