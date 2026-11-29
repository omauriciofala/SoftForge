import React, { useState } from "react";
import { QueryClient, QueryClientContext } from "@tanstack/react-query";
import { AXIOS_INSTANCE } from "@/lib/api-client";

export type FavoriteFolderTargetType = "group" | "contact";

export interface ConversaFavoriteFolder {
  id: string;
  workspace_id: string;
  name: string;
  slug?: string;
  target_type: FavoriteFolderTargetType;
  sort_order: number;
  items_count: number;
  unread_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConversaSidebarSummary {
  inbox_unread_count: number;
  groups_unread_count: number;
  folders: ConversaFavoriteFolder[];
}

export interface ConversaFavoriteContactItem {
  contact_id: string;
  contact_name: string;
  contact_slug?: string;
  contact_wa_identity: string;
  contact_phone?: string | null;
  contact_person_id?: string | null;
  contact_person_name?: string | null;
  contact_organization_person_id?: string | null;
  contact_organization_person_name?: string | null;
  channel: string;
  thread_id?: string | null;
  thread_code?: string | null;
  status: string;
  unread_count: number;
  ai_paused: boolean;
  window_open: boolean;
  last_inbound_at?: string | null;
  last_message_at?: string | null;
  last_message_preview?: string | null;
  last_message_direction?: string | null;
  last_message_status?: string | null;
  started_at?: string | null;
  closed_at?: string | null;
  messages_count: number;
  contact_favorite_folder_id?: string | null;
  contact_favorite_folder_name?: string | null;
  contact_favorite_folder_slug?: string | null;
}

export interface ConversaFavoriteFolderCreatePayload {
  name: string;
  target_type: FavoriteFolderTargetType;
}

export interface ConversaFavoriteFolderUpdatePayload {
  name?: string;
  sort_order?: number;
}

export const CONVERSA_FAVORITES_CHANGED_EVENT = "softforge:conversa-favorites-changed";

export function notifyConversaFavoritesChanged(workspaceId: string): void {
  if (typeof window === "undefined" || !workspaceId) return;
  window.dispatchEvent(
    new CustomEvent(CONVERSA_FAVORITES_CHANGED_EVENT, {
      detail: { workspaceId },
    })
  );
}

export function useOptionalQueryClient(): QueryClient | undefined {
  return React.useContext(QueryClientContext);
}

export function useSafeQueryClient(): QueryClient {
  const existing = React.useContext(QueryClientContext);
  const [fallbackClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: false,
            gcTime: 0,
          },
        },
      })
  );
  return existing ?? fallbackClient;
}

export const conversaFavoritesKeys = {
  all: ["conversa_favorites"] as const,
  workspace: (workspaceId: string) =>
    ["conversa_favorites", workspaceId] as const,
  sidebarSummary: (workspaceId: string) =>
    ["conversa_favorites", workspaceId, "sidebar-summary"] as const,
  folders: (workspaceId: string) =>
    ["conversa_favorites", workspaceId, "folders"] as const,
  folderContacts: (workspaceId: string, folderId: string, q?: string) =>
    ["conversa_favorites", workspaceId, "folders", folderId, "contacts", q || ""] as const,
};

export const conversaFavoritesApi = {
  async getSidebarSummary(workspaceId: string): Promise<ConversaSidebarSummary> {
    const res = await AXIOS_INSTANCE.get<unknown>(
      `/api/v1/workspaces/${workspaceId}/conversa/favorites/sidebar-summary`
    );
    const data = res?.data;
    if (!data || typeof data !== "object" || Array.isArray(data)) {
      return {
        inbox_unread_count: 0,
        groups_unread_count: 0,
        folders: [],
      };
    }
    const record = data as Partial<ConversaSidebarSummary>;
    return {
      inbox_unread_count:
        typeof record.inbox_unread_count === "number" ? record.inbox_unread_count : 0,
      groups_unread_count:
        typeof record.groups_unread_count === "number" ? record.groups_unread_count : 0,
      folders: Array.isArray(record.folders) ? record.folders : [],
    };
  },

  async listFolders(workspaceId: string): Promise<ConversaFavoriteFolder[]> {
    const res = await AXIOS_INSTANCE.get<unknown>(
      `/api/v1/workspaces/${workspaceId}/conversa/favorites/folders`
    );
    return Array.isArray(res?.data) ? (res.data as ConversaFavoriteFolder[]) : [];
  },

  async createFolder(
    workspaceId: string,
    payload: ConversaFavoriteFolderCreatePayload
  ): Promise<ConversaFavoriteFolder> {
    const res = await AXIOS_INSTANCE.post<ConversaFavoriteFolder>(
      `/api/v1/workspaces/${workspaceId}/conversa/favorites/folders`,
      payload
    );
    return res.data;
  },

  async updateFolder(
    workspaceId: string,
    folderId: string,
    payload: ConversaFavoriteFolderUpdatePayload
  ): Promise<ConversaFavoriteFolder> {
    const res = await AXIOS_INSTANCE.patch<ConversaFavoriteFolder>(
      `/api/v1/workspaces/${workspaceId}/conversa/favorites/folders/${folderId}`,
      payload
    );
    return res.data;
  },

  async deleteFolder(workspaceId: string, folderId: string): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${workspaceId}/conversa/favorites/folders/${folderId}`
    );
  },

  async listFolderContacts(
    workspaceId: string,
    folderId: string,
    q?: string
  ): Promise<ConversaFavoriteContactItem[]> {
    const cleanQ = q?.trim();
    const qs = cleanQ ? `?q=${encodeURIComponent(cleanQ)}` : "";
    const res = await AXIOS_INSTANCE.get<unknown>(
      `/api/v1/workspaces/${workspaceId}/conversa/favorites/folders/${folderId}/contacts${qs}`
    );
    return Array.isArray(res?.data) ? (res.data as ConversaFavoriteContactItem[]) : [];
  },

  async assignItem(
    workspaceId: string,
    folderId: string,
    itemId: string
  ): Promise<ConversaFavoriteFolder> {
    const res = await AXIOS_INSTANCE.post<ConversaFavoriteFolder>(
      `/api/v1/workspaces/${workspaceId}/conversa/favorites/folders/${folderId}/items`,
      { item_id: itemId }
    );
    return res.data;
  },

  async removeItem(
    workspaceId: string,
    folderId: string,
    itemId: string
  ): Promise<void> {
    await AXIOS_INSTANCE.delete(
      `/api/v1/workspaces/${workspaceId}/conversa/favorites/folders/${folderId}/items/${itemId}`
    );
  },
};
