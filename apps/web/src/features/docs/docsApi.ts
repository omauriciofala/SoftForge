import { AXIOS_INSTANCE } from "@/lib/api-client";

export type DocsVisibility = "public" | "internal";
export type DocsPageStatus = "draft" | "published";
export type DocsSearchEntityType = "shelf" | "book" | "chapter" | "page";

export interface DocsShelfBookRef {
  id: string;
  slug: string;
  name: string;
  description: string;
  cover_url?: string | null;
  visibility: DocsVisibility;
  is_developer_manual: boolean;
  pages_count: number;
}

export interface DocsShelfSummary {
  id: string;
  workspace_id: string;
  slug: string;
  name: string;
  description: string;
  cover_file_id?: string | null;
  cover_url?: string | null;
  visibility: DocsVisibility;
  sort_order: number;
  tags: string[];
  is_active: boolean;
  books_count: number;
  books: DocsShelfBookRef[];
  created_at: string;
  updated_at: string;
}

export interface DocsBookSummary {
  id: string;
  workspace_id: string;
  slug: string;
  name: string;
  description: string;
  cover_file_id?: string | null;
  cover_url?: string | null;
  visibility: DocsVisibility;
  is_developer_manual: boolean;
  sort_order: number;
  tags: string[];
  is_active: boolean;
  shelf_ids: string[];
  shelf_slugs: string[];
  chapters_count: number;
  pages_count: number;
  created_at: string;
  updated_at: string;
}

export interface DocsShelfDetail {
  id: string;
  workspace_id: string;
  slug: string;
  name: string;
  description: string;
  cover_file_id?: string | null;
  cover_url?: string | null;
  visibility: DocsVisibility;
  sort_order: number;
  tags: string[];
  is_active: boolean;
  books_count: number;
  books: DocsBookSummary[];
  created_at: string;
  updated_at: string;
}

export interface DocsPageSummary {
  id: string;
  workspace_id: string;
  book_id: string;
  chapter_id?: string | null;
  slug: string;
  title: string;
  summary: string;
  visibility: DocsVisibility;
  status: DocsPageStatus;
  sort_order: number;
  tags: string[];
  current_revision_number: number;
  view_count: number;
  published_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocsChapter {
  id: string;
  workspace_id: string;
  book_id: string;
  slug: string;
  name: string;
  description: string;
  sort_order: number;
  tags: string[];
  pages: DocsPageSummary[];
  created_at: string;
  updated_at: string;
}

export interface DocsBookTree extends DocsBookSummary {
  chapters: DocsChapter[];
  loose_pages: DocsPageSummary[];
}

export interface DocsPageNavRef {
  id: string;
  slug: string;
  title: string;
  chapter_name?: string | null;
}

export interface DocsPageHeading {
  level: number;
  text: string;
  anchor: string;
}

export interface DocsPageDetail extends DocsPageSummary {
  content_md: string;
  book_slug: string;
  book_name: string;
  book_visibility: DocsVisibility;
  chapter_slug?: string | null;
  chapter_name?: string | null;
  revisions_count: number;
  prev_page?: DocsPageNavRef | null;
  next_page?: DocsPageNavRef | null;
  headings: DocsPageHeading[];
}

export interface DocsPageRevisionSummary {
  id: string;
  workspace_id: string;
  page_id: string;
  revision_number: number;
  title: string;
  summary: string;
  change_note: string;
  created_by_id?: string | null;
  created_by_name: string;
  created_at: string;
}

export interface DocsPageRevisionDetail extends DocsPageRevisionSummary {
  content_md: string;
}

export interface DocsPageRestoreResponse {
  restored_from_revision: number;
  page: DocsPageDetail;
}

export interface DocsStatsSummary {
  total_shelves: number;
  total_books: number;
  total_chapters: number;
  total_pages: number;
  public_pages: number;
  internal_pages: number;
  draft_pages: number;
}

export interface DocsBootstrap {
  workspace_id: string;
  shelves: DocsShelfSummary[];
  books: DocsBookSummary[];
  recent_pages: DocsPageSummary[];
  stats: DocsStatsSummary;
}

export interface DocsSearchHit {
  entity_type: DocsSearchEntityType;
  id: string;
  slug: string;
  book_slug?: string | null;
  title: string;
  snippet: string;
  visibility: DocsVisibility;
  status?: DocsPageStatus | null;
  tags: string[];
  updated_at: string;
}

export interface DocsSearchResponse {
  query: string;
  total: number;
  items: DocsSearchHit[];
}

export interface PublicDocsBootstrap {
  authenticated: boolean;
  user_email?: string | null;
  user_name?: string | null;
  can_edit_admin: boolean;
  shelves: DocsShelfSummary[];
  uncategorized_books: DocsBookSummary[];
  developer_book?: DocsBookSummary | null;
  total_shelves: number;
  total_books: number;
  total_pages: number;
}

export interface PublicDevelopersPortal {
  authenticated: boolean;
  can_edit_admin: boolean;
  book?: DocsBookTree | null;
  openapi_json_url: string;
  openapi_yaml_url: string;
  llms_txt_url: string;
  llms_full_txt_url: string;
  mcp_endpoint_url: string;
}

export interface DocsShelfPayload {
  slug?: string;
  name: string;
  description: string;
  cover_file_id?: string | null;
  visibility: DocsVisibility;
  sort_order: number;
  tags: string[];
  is_active: boolean;
  book_ids: string[];
}

export interface DocsBookPayload {
  slug?: string;
  name: string;
  description: string;
  cover_file_id?: string | null;
  visibility: DocsVisibility;
  is_developer_manual: boolean;
  sort_order: number;
  tags: string[];
  is_active: boolean;
  shelf_ids: string[];
}

export interface DocsChapterPayload {
  slug?: string;
  name: string;
  description: string;
  sort_order: number;
  tags: string[];
}

export interface DocsPagePayload {
  slug?: string;
  chapter_id?: string | null;
  clear_chapter?: boolean;
  title: string;
  summary: string;
  content_md: string;
  visibility: DocsVisibility;
  status: DocsPageStatus;
  sort_order: number;
  tags: string[];
  change_note: string;
}

export const docsKeys = {
  all: ["docs"] as const,
  bootstrap: (wsId: string) => [...docsKeys.all, "bootstrap", wsId] as const,
  bookTree: (wsId: string, bookId: string) => [...docsKeys.all, "book-tree", wsId, bookId] as const,
  pageDetail: (wsId: string, pageId: string) => [...docsKeys.all, "page", wsId, pageId] as const,
  revisions: (wsId: string, pageId: string) => [...docsKeys.all, "revisions", wsId, pageId] as const,
  publicBootstrap: (authFlag: boolean) => [...docsKeys.all, "public-bootstrap", authFlag] as const,
  publicDevelopers: (authFlag: boolean) => [...docsKeys.all, "public-developers", authFlag] as const,
};

export function resolveDocsPublicOrigin(): string {
  if (typeof window === "undefined") return "https://docs.redepronta.com";
  const host = (window.location.hostname || "").trim().toLowerCase();
  if (host.startsWith("docs.") || host.startsWith("dev2-docs.") || host.startsWith("dev-docs.")) {
    return window.location.origin.replace(/\/+$/, "");
  }
  if (host === "dev2-sf.redepronta.com" || host === "dev-sf.redepronta.com") {
    return "https://dev2-docs.redepronta.com";
  }
  if (host === "sf.redepronta.com") {
    return "https://docs.redepronta.com";
  }
  if (host.endsWith(".agy1.redepronta.com")) {
    return host.startsWith("dev2-") || host.startsWith("dev-")
      ? "https://dev2-docs.agy1.redepronta.com"
      : "https://docs.agy1.redepronta.com";
  }
  return `${window.location.origin.replace(/\/+$/, "")}/portal-docs`;
}

export function resolveSoftForgeAdminOrigin(): string {
  if (typeof window === "undefined") return "https://sf.redepronta.com";
  const host = (window.location.hostname || "").trim().toLowerCase();
  if (host === "dev2-docs.redepronta.com" || host === "dev-docs.redepronta.com") {
    return "https://dev2-sf.redepronta.com";
  }
  if (host === "docs.redepronta.com") {
    return "https://sf.redepronta.com";
  }
  if (host === "dev2-docs.agy1.redepronta.com" || host === "dev-docs.agy1.redepronta.com") {
    return "https://dev2-sf.agy1.redepronta.com";
  }
  if (host === "docs.agy1.redepronta.com") {
    return "https://sf.agy1.redepronta.com";
  }
  return window.location.origin.replace(/\/+$/, "");
}

export function resolveDocsPortalTargetUrl(
  portalOrigin: string,
  context?: {
    section?: "estantes" | "livros" | "manual-dev" | "busca";
    shelfSlug?: string | null;
    bookSlug?: string | null;
    isDeveloperManual?: boolean;
  }
): string {
  const base = portalOrigin.replace(/\/+$/, "");
  if (context?.bookSlug) {
    if (context.isDeveloperManual && context.section === "manual-dev") {
      return `${base}/developers`;
    }
    return `${base}/livros/${encodeURIComponent(context.bookSlug)}`;
  }
  if (context?.shelfSlug) {
    return `${base}/estantes/${encodeURIComponent(context.shelfSlug)}`;
  }
  if (context?.section === "manual-dev") {
    return `${base}/developers`;
  }
  return `${base}/`;
}

export const docsApi = {
  getBootstrap: async (wsId: string): Promise<DocsBootstrap> => {
    const res = await AXIOS_INSTANCE.get<DocsBootstrap>(`/api/v1/workspaces/${wsId}/docs/bootstrap`);
    return res.data;
  },
  createShelf: async (wsId: string, payload: DocsShelfPayload): Promise<DocsShelfDetail> => {
    const res = await AXIOS_INSTANCE.post<DocsShelfDetail>(`/api/v1/workspaces/${wsId}/docs/shelves`, payload);
    return res.data;
  },
  updateShelf: async (wsId: string, shelfId: string, payload: Partial<DocsShelfPayload>): Promise<DocsShelfDetail> => {
    const res = await AXIOS_INSTANCE.put<DocsShelfDetail>(`/api/v1/workspaces/${wsId}/docs/shelves/${shelfId}`, payload);
    return res.data;
  },
  deleteShelf: async (wsId: string, shelfId: string): Promise<void> => {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/docs/shelves/${shelfId}`);
  },
  getBookTree: async (wsId: string, bookId: string): Promise<DocsBookTree> => {
    const res = await AXIOS_INSTANCE.get<DocsBookTree>(`/api/v1/workspaces/${wsId}/docs/books/${bookId}`);
    return res.data;
  },
  createBook: async (wsId: string, payload: DocsBookPayload): Promise<DocsBookTree> => {
    const res = await AXIOS_INSTANCE.post<DocsBookTree>(`/api/v1/workspaces/${wsId}/docs/books`, payload);
    return res.data;
  },
  updateBook: async (wsId: string, bookId: string, payload: Partial<DocsBookPayload>): Promise<DocsBookTree> => {
    const res = await AXIOS_INSTANCE.put<DocsBookTree>(`/api/v1/workspaces/${wsId}/docs/books/${bookId}`, payload);
    return res.data;
  },
  deleteBook: async (wsId: string, bookId: string): Promise<void> => {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/docs/books/${bookId}`);
  },
  createChapter: async (wsId: string, bookId: string, payload: DocsChapterPayload): Promise<DocsChapter> => {
    const res = await AXIOS_INSTANCE.post<DocsChapter>(`/api/v1/workspaces/${wsId}/docs/books/${bookId}/chapters`, payload);
    return res.data;
  },
  updateChapter: async (wsId: string, chapterId: string, payload: Partial<DocsChapterPayload>): Promise<DocsChapter> => {
    const res = await AXIOS_INSTANCE.put<DocsChapter>(`/api/v1/workspaces/${wsId}/docs/chapters/${chapterId}`, payload);
    return res.data;
  },
  deleteChapter: async (wsId: string, chapterId: string): Promise<void> => {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/docs/chapters/${chapterId}`);
  },
  getPageDetail: async (wsId: string, pageId: string): Promise<DocsPageDetail> => {
    const res = await AXIOS_INSTANCE.get<DocsPageDetail>(`/api/v1/workspaces/${wsId}/docs/pages/${pageId}`);
    return res.data;
  },
  createPage: async (wsId: string, bookId: string, payload: DocsPagePayload): Promise<DocsPageDetail> => {
    const res = await AXIOS_INSTANCE.post<DocsPageDetail>(`/api/v1/workspaces/${wsId}/docs/books/${bookId}/pages`, payload);
    return res.data;
  },
  updatePage: async (wsId: string, pageId: string, payload: Partial<DocsPagePayload>): Promise<DocsPageDetail> => {
    const res = await AXIOS_INSTANCE.put<DocsPageDetail>(`/api/v1/workspaces/${wsId}/docs/pages/${pageId}`, payload);
    return res.data;
  },
  deletePage: async (wsId: string, pageId: string): Promise<void> => {
    await AXIOS_INSTANCE.delete(`/api/v1/workspaces/${wsId}/docs/pages/${pageId}`);
  },
  listPageRevisions: async (wsId: string, pageId: string): Promise<DocsPageRevisionSummary[]> => {
    const res = await AXIOS_INSTANCE.get<DocsPageRevisionSummary[]>(`/api/v1/workspaces/${wsId}/docs/pages/${pageId}/revisions`);
    return res.data;
  },
  getPageRevision: async (wsId: string, pageId: string, revisionId: string): Promise<DocsPageRevisionDetail> => {
    const res = await AXIOS_INSTANCE.get<DocsPageRevisionDetail>(`/api/v1/workspaces/${wsId}/docs/pages/${pageId}/revisions/${revisionId}`);
    return res.data;
  },
  restorePageRevision: async (wsId: string, pageId: string, revisionId: string): Promise<DocsPageRestoreResponse> => {
    const res = await AXIOS_INSTANCE.post<DocsPageRestoreResponse>(`/api/v1/workspaces/${wsId}/docs/pages/${pageId}/revisions/${revisionId}/restore`);
    return res.data;
  },
  searchWorkspace: async (wsId: string, query: string, visibility?: DocsVisibility): Promise<DocsSearchResponse> => {
    const res = await AXIOS_INSTANCE.get<DocsSearchResponse>(`/api/v1/workspaces/${wsId}/docs/search`, {
      params: { q: query, ...(visibility ? { visibility } : {}) },
    });
    return res.data;
  },
  getPublicBootstrap: async (): Promise<PublicDocsBootstrap> => {
    const res = await AXIOS_INSTANCE.get<PublicDocsBootstrap>("/api/v1/docs/public/bootstrap");
    return res.data;
  },
  getPublicShelf: async (slug: string): Promise<DocsShelfDetail> => {
    const res = await AXIOS_INSTANCE.get<DocsShelfDetail>(`/api/v1/docs/public/shelves/${encodeURIComponent(slug)}`);
    return res.data;
  },
  getPublicBook: async (slug: string): Promise<DocsBookTree> => {
    const res = await AXIOS_INSTANCE.get<DocsBookTree>(`/api/v1/docs/public/books/${encodeURIComponent(slug)}`);
    return res.data;
  },
  getPublicPage: async (bookSlug: string, pageSlug: string): Promise<DocsPageDetail> => {
    const res = await AXIOS_INSTANCE.get<DocsPageDetail>(
      `/api/v1/docs/public/books/${encodeURIComponent(bookSlug)}/pages/${encodeURIComponent(pageSlug)}`
    );
    return res.data;
  },
  getPublicDevelopers: async (): Promise<PublicDevelopersPortal> => {
    const res = await AXIOS_INSTANCE.get<PublicDevelopersPortal>("/api/v1/docs/public/developers");
    return res.data;
  },
  getPublicDeveloperPage: async (pageSlug: string): Promise<DocsPageDetail> => {
    const res = await AXIOS_INSTANCE.get<DocsPageDetail>(
      `/api/v1/docs/public/developers/${encodeURIComponent(pageSlug)}`
    );
    return res.data;
  },
  searchPublic: async (query: string, bookSlug?: string): Promise<DocsSearchResponse> => {
    const res = await AXIOS_INSTANCE.get<DocsSearchResponse>("/api/v1/docs/public/search", {
      params: { q: query, ...(bookSlug ? { book_slug: bookSlug } : {}) },
    });
    return res.data;
  },
};
