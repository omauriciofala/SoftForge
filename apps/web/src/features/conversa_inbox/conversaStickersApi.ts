import { useMutation, useQuery } from "@tanstack/react-query";
import { useSafeQueryClient } from "@/features/conversa_favorites/conversaFavoritesApi";
import { AXIOS_INSTANCE } from "@/lib/api-client";

export interface ConversaStickerItem {
  id: string;
  pack_id: string;
  stored_file_id: string;
  media_url: string;
  filename: string;
  label?: string | null;
  emojis: string[];
  keywords?: string | null;
  is_animated: boolean;
  is_favorite: boolean;
  use_count: number;
  last_used_at?: string | null;
  sort_order: number;
  created_at: string;
}

export interface ConversaStickerPack {
  id: string;
  workspace_id: string;
  name: string;
  slug: string;
  description?: string | null;
  cover_stored_file_id?: string | null;
  cover_media_url?: string | null;
  sort_order: number;
  stickers_count: number;
  stickers: ConversaStickerItem[];
  created_at: string;
  updated_at: string;
}

export interface ConversaStickerStandaloneItem {
  stored_file_id: string;
  sticker_id?: string | null;
  pack_id?: string | null;
  pack_name?: string | null;
  media_url: string;
  filename: string;
  label?: string | null;
  emojis: string[];
  keywords?: string | null;
  is_animated: boolean;
  is_favorite: boolean;
  use_count: number;
  last_used_at?: string | null;
  created_at?: string | null;
}

export interface ConversaStickerLibraryResponse {
  packs: ConversaStickerPack[];
  favorites: ConversaStickerStandaloneItem[];
  recents: ConversaStickerStandaloneItem[];
  received: ConversaStickerStandaloneItem[];
}

export interface ConversaMessageReactionResponse {
  message_id: string;
  external_id?: string | null;
  emoji: string;
  reactions_json: Record<string, unknown>;
}

export const conversaStickersKeys = {
  all: (workspaceId: string) => ["conversa-stickers", workspaceId] as const,
  library: (workspaceId: string) => ["conversa-stickers", workspaceId, "library"] as const,
};

export async function fetchStickerLibrary(
  workspaceId: string
): Promise<ConversaStickerLibraryResponse> {
  const { data } = await AXIOS_INSTANCE.get<ConversaStickerLibraryResponse>(
    `/api/v1/workspaces/${workspaceId}/conversa/stickers/library`
  );
  return data;
}

export async function createStickerPack(
  workspaceId: string,
  payload: { name: string; description?: string | null }
): Promise<ConversaStickerPack> {
  const { data } = await AXIOS_INSTANCE.post<ConversaStickerPack>(
    `/api/v1/workspaces/${workspaceId}/conversa/sticker-packs`,
    payload
  );
  return data;
}

export async function updateStickerPack(
  workspaceId: string,
  packId: string,
  payload: {
    name?: string;
    description?: string | null;
    cover_stored_file_id?: string | null;
    sort_order?: number;
  }
): Promise<ConversaStickerPack> {
  const { data } = await AXIOS_INSTANCE.patch<ConversaStickerPack>(
    `/api/v1/workspaces/${workspaceId}/conversa/sticker-packs/${packId}`,
    payload
  );
  return data;
}

export async function deleteStickerPack(workspaceId: string, packId: string): Promise<void> {
  await AXIOS_INSTANCE.delete(
    `/api/v1/workspaces/${workspaceId}/conversa/sticker-packs/${packId}`
  );
}

export async function uploadStickersToPack(
  workspaceId: string,
  packId: string,
  files: File[],
  meta?: { label?: string; keywords?: string; emojis?: string }
): Promise<ConversaStickerItem[]> {
  const form = new FormData();
  for (const file of files) {
    form.append("files", file);
  }
  if (meta?.label?.trim()) form.append("label", meta.label.trim());
  if (meta?.keywords?.trim()) form.append("keywords", meta.keywords.trim());
  if (meta?.emojis?.trim()) form.append("emojis", meta.emojis.trim());

  const { data } = await AXIOS_INSTANCE.post<ConversaStickerItem[]>(
    `/api/v1/workspaces/${workspaceId}/conversa/sticker-packs/${packId}/stickers`,
    form,
    { headers: { "Content-Type": "multipart/form-data" } }
  );
  return data;
}

export async function addStickerFromFile(
  workspaceId: string,
  packId: string,
  payload: {
    stored_file_id: string;
    label?: string | null;
    emojis?: string[];
    keywords?: string | null;
  }
): Promise<ConversaStickerItem> {
  const { data } = await AXIOS_INSTANCE.post<ConversaStickerItem>(
    `/api/v1/workspaces/${workspaceId}/conversa/sticker-packs/${packId}/stickers/from-file`,
    payload
  );
  return data;
}

export async function updateSticker(
  workspaceId: string,
  stickerId: string,
  payload: {
    label?: string | null;
    emojis?: string[];
    keywords?: string | null;
    sort_order?: number;
  }
): Promise<ConversaStickerItem> {
  const { data } = await AXIOS_INSTANCE.patch<ConversaStickerItem>(
    `/api/v1/workspaces/${workspaceId}/conversa/stickers/${stickerId}`,
    payload
  );
  return data;
}

export async function deleteSticker(workspaceId: string, stickerId: string): Promise<void> {
  await AXIOS_INSTANCE.delete(
    `/api/v1/workspaces/${workspaceId}/conversa/stickers/${stickerId}`
  );
}

export async function setStickerFavorite(
  workspaceId: string,
  storedFileId: string,
  isFavorite: boolean
): Promise<{ stored_file_id: string; is_favorite: boolean }> {
  if (isFavorite) {
    const { data } = await AXIOS_INSTANCE.post<{ stored_file_id: string; is_favorite: boolean }>(
      `/api/v1/workspaces/${workspaceId}/conversa/stickers/favorites/${storedFileId}`
    );
    return data;
  }
  const { data } = await AXIOS_INSTANCE.delete<{ stored_file_id: string; is_favorite: boolean }>(
    `/api/v1/workspaces/${workspaceId}/conversa/stickers/favorites/${storedFileId}`
  );
  return data;
}

export async function reactToGroupMessage(
  workspaceId: string,
  groupId: string,
  messageId: string,
  emoji: string
): Promise<ConversaMessageReactionResponse> {
  const { data } = await AXIOS_INSTANCE.post<ConversaMessageReactionResponse>(
    `/api/v1/workspaces/${workspaceId}/conversa/groups/${groupId}/messages/${messageId}/reactions`,
    { emoji }
  );
  return data;
}

export async function reactToThreadMessage(
  workspaceId: string,
  threadId: string,
  messageId: string,
  emoji: string
): Promise<ConversaMessageReactionResponse> {
  const { data } = await AXIOS_INSTANCE.post<ConversaMessageReactionResponse>(
    `/api/v1/workspaces/${workspaceId}/conversa/threads/${threadId}/messages/${messageId}/reactions`,
    { emoji }
  );
  return data;
}

export function useStickerLibrary(workspaceId: string | undefined, enabled: boolean) {
  const queryClient = useSafeQueryClient();
  return useQuery(
    {
      queryKey: conversaStickersKeys.library(workspaceId ?? ""),
      queryFn: () => fetchStickerLibrary(workspaceId!),
      enabled: Boolean(workspaceId) && enabled,
      staleTime: 30_000,
    },
    queryClient
  );
}

export function useCreateStickerPack(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: (payload: { name: string; description?: string | null }) =>
        createStickerPack(workspaceId, payload),
      onSuccess: () => {
        void queryClient.invalidateQueries({ queryKey: conversaStickersKeys.all(workspaceId) });
      },
    },
    queryClient
  );
}

export function useUpdateStickerPack(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: ({
        packId,
        payload,
      }: {
        packId: string;
        payload: {
          name?: string;
          description?: string | null;
          cover_stored_file_id?: string | null;
        };
      }) => updateStickerPack(workspaceId, packId, payload),
      onSuccess: () => {
        void queryClient.invalidateQueries({ queryKey: conversaStickersKeys.all(workspaceId) });
      },
    },
    queryClient
  );
}

export function useDeleteStickerPack(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: (packId: string) => deleteStickerPack(workspaceId, packId),
      onSuccess: () => {
        void queryClient.invalidateQueries({ queryKey: conversaStickersKeys.all(workspaceId) });
      },
    },
    queryClient
  );
}

export function useUploadStickersToPack(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: ({
        packId,
        files,
        meta,
      }: {
        packId: string;
        files: File[];
        meta?: { label?: string; keywords?: string; emojis?: string };
      }) => uploadStickersToPack(workspaceId, packId, files, meta),
      onSuccess: () => {
        void queryClient.invalidateQueries({ queryKey: conversaStickersKeys.all(workspaceId) });
      },
    },
    queryClient
  );
}

export function useAddStickerFromFile(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: ({
        packId,
        payload,
      }: {
        packId: string;
        payload: {
          stored_file_id: string;
          label?: string | null;
          emojis?: string[];
          keywords?: string | null;
        };
      }) => addStickerFromFile(workspaceId, packId, payload),
      onSuccess: () => {
        void queryClient.invalidateQueries({ queryKey: conversaStickersKeys.all(workspaceId) });
      },
    },
    queryClient
  );
}

export function useUpdateSticker(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: ({
        stickerId,
        payload,
      }: {
        stickerId: string;
        payload: { label?: string | null; emojis?: string[]; keywords?: string | null };
      }) => updateSticker(workspaceId, stickerId, payload),
      onSuccess: () => {
        void queryClient.invalidateQueries({ queryKey: conversaStickersKeys.all(workspaceId) });
      },
    },
    queryClient
  );
}

export function useDeleteSticker(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: (stickerId: string) => deleteSticker(workspaceId, stickerId),
      onSuccess: () => {
        void queryClient.invalidateQueries({ queryKey: conversaStickersKeys.all(workspaceId) });
      },
    },
    queryClient
  );
}

export function useToggleStickerFavorite(workspaceId: string) {
  const queryClient = useSafeQueryClient();
  return useMutation(
    {
      mutationFn: ({
        storedFileId,
        isFavorite,
      }: {
        storedFileId: string;
        isFavorite: boolean;
      }) => setStickerFavorite(workspaceId, storedFileId, isFavorite),
      onMutate: async ({ storedFileId, isFavorite }) => {
        const key = conversaStickersKeys.library(workspaceId);
        await queryClient.cancelQueries({ queryKey: key });
        const previous = queryClient.getQueryData<ConversaStickerLibraryResponse>(key);
        if (previous) {
          queryClient.setQueryData<ConversaStickerLibraryResponse>(key, {
            ...previous,
            packs: previous.packs.map((pack) => ({
              ...pack,
              stickers: pack.stickers.map((s) =>
                s.stored_file_id === storedFileId ? { ...s, is_favorite: isFavorite } : s
              ),
            })),
            recents: previous.recents.map((item) =>
              item.stored_file_id === storedFileId ? { ...item, is_favorite: isFavorite } : item
            ),
            received: previous.received.map((item) =>
              item.stored_file_id === storedFileId ? { ...item, is_favorite: isFavorite } : item
            ),
            favorites: isFavorite
              ? previous.favorites.some((f) => f.stored_file_id === storedFileId)
                ? previous.favorites
                : previous.favorites
              : previous.favorites.filter((f) => f.stored_file_id !== storedFileId),
          });
        }
        return { previous };
      },
      onError: (_err, _vars, ctx) => {
        if (ctx?.previous) {
          queryClient.setQueryData(conversaStickersKeys.library(workspaceId), ctx.previous);
        }
      },
      onSettled: () => {
        void queryClient.invalidateQueries({ queryKey: conversaStickersKeys.all(workspaceId) });
      },
    },
    queryClient
  );
}
