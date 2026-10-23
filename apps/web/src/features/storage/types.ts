export interface StoredFileItem {
  id: string;
  workspace_id?: string | null;
  uploaded_by_user_id: string;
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
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function isImageContentType(contentType?: string | null): boolean {
  return Boolean(contentType && contentType.toLowerCase().startsWith("image/"));
}
