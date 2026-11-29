import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ChatConversationComposer } from "@/features/conversa_inbox/components/ChatConversationComposer";
import { ChatMessageComposer } from "@/features/conversa_inbox/components/ChatMessageComposer";
import { ChatMessageReactionsBar } from "@/features/conversa_inbox/components/ChatMessageReactions";
import { ChatStickerSaveToPackModal } from "@/features/conversa_inbox/components/ChatStickerSaveToPackModal";
import { StickerPackManagerModal } from "@/features/conversa_inbox/components/StickerPackManagerModal";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-stk-1",
  name: "Workspace Figurinhas",
  slug: "ws-stk",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-29T10:00:00Z",
};

vi.mock("@/features/auth/AuthContext", async (importOriginal) => {
  const mod = (await importOriginal()) as Record<string, unknown>;
  return {
    ...mod,
    useOptionalAuth: () => ({
      user: {
        id: "u-1",
        email: "mauricio@redepronta.com",
        full_name: "Maurício Operador",
        is_active: true,
        is_superuser: false,
        created_at: "2026-11-29T00:00:00Z",
      },
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn(),
      updateUser: vi.fn(),
    }),
  };
});

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/crm/grupos",
    search: "",
    segments: ["crm", "grupos"],
    navigate: vi.fn(),
  }),
}));

describe("8VE-XSY — Seletor Unificado [Emojis | Figurinhas], Pacotes, Timeline e Reações", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    cleanup();
  });

  it("abre popover de emojis no composer, busca em PT-BR e insere inline no cursor sem quebras", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn(async () => true);

    render(
      <ChatMessageComposer
        workspaceId={mockWs.id}
        entityKey="grp-emoji-1"
        sending={false}
        placeholder="Mensagem..."
        onSend={onSend}
        onOpenLocalFilePicker={vi.fn()}
        onOpenStoragePicker={vi.fn()}
      />
    );

    const textarea = screen.getByLabelText("Mensagem") as HTMLTextAreaElement;
    await user.type(textarea, "Bom dia");

    await user.click(screen.getByTestId("composer-emoji-sticker-btn"));
    expect(screen.getByTestId("chat-emoji-sticker-popover")).toBeInTheDocument();

    const searchInput = screen.getByLabelText("Buscar emoji");
    await user.type(searchInput, "cafe");

    const coffeeBtn = await screen.findByRole("button", { name: "Café" });
    await user.click(coffeeBtn);

    expect(textarea.value).toBe("Bom dia☕");
  });

  it("envia figurinha imediatamente ao clicar na aba Figurinhas respeitando replyTarget ativo", async () => {
    const user = userEvent.setup();
    const onCancelReply = vi.fn();
    const onMessageSent = vi.fn();

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/stickers/library")) {
        return {
          data: {
            packs: [
              {
                id: "pack-1",
                workspace_id: mockWs.id,
                name: "Atendimento",
                slug: "atendimento",
                description: null,
                cover_stored_file_id: "sf-1",
                cover_media_url: "/api/v1/workspaces/ws-stk-1/storage/files/sf-1/download",
                sort_order: 0,
                stickers_count: 1,
                stickers: [
                  {
                    id: "st-1",
                    pack_id: "pack-1",
                    stored_file_id: "sf-1",
                    media_url: "/api/v1/workspaces/ws-stk-1/storage/files/sf-1/download",
                    filename: "ola.webp",
                    label: "Olá",
                    emojis: ["👋"],
                    keywords: "ola saudacao",
                    is_animated: false,
                    is_favorite: false,
                    use_count: 2,
                    last_used_at: "2026-11-29T12:00:00Z",
                    sort_order: 0,
                    created_at: "2026-11-29T12:00:00Z",
                  },
                ],
                created_at: "2026-11-29T12:00:00Z",
                updated_at: "2026-11-29T12:00:00Z",
              },
            ],
            favorites: [],
            recents: [
              {
                stored_file_id: "sf-1",
                sticker_id: "st-1",
                pack_id: "pack-1",
                pack_name: "Atendimento",
                media_url: "/api/v1/workspaces/ws-stk-1/storage/files/sf-1/download",
                filename: "ola.webp",
                label: "Olá",
                emojis: ["👋"],
                keywords: "ola",
                is_animated: false,
                is_favorite: false,
                use_count: 2,
              },
            ],
            received: [],
          },
        } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: { id: "msg-out-1" },
    } as never);

    render(
      <ChatConversationComposer
        workspaceId={mockWs.id}
        entityKey="grp-1"
        postMessagesUrl={`/api/v1/workspaces/${mockWs.id}/conversa/groups/grp-1/messages`}
        replyTarget={{
          messageId: "msg-orig-1",
          externalId: "WA_ORIG_1",
          senderName: "Cliente",
          quotedParticipant: "5511999990000@s.whatsapp.net",
          previewText: "Oi!",
          mediaType: "text",
        }}
        onCancelReply={onCancelReply}
        onMessageSent={onMessageSent}
      />
    );

    await user.click(screen.getByTestId("composer-emoji-sticker-btn"));
    await user.click(screen.getByTestId("popover-tab-stickers"));

    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith(
        expect.stringContaining("/conversa/stickers/library")
      );
    });

    const stickerBtn = await screen.findByTestId("sticker-pick-sf-1");
    await user.click(stickerBtn);

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/groups/grp-1/messages`,
        expect.objectContaining({
          message_type: "sticker",
          stored_file_id: "sf-1",
          quoted_message_id: "WA_ORIG_1",
        })
      );
    });
    expect(onCancelReply).toHaveBeenCalled();
    expect(onMessageSent).toHaveBeenCalled();
  });

  it("permite criar pacote e enviar figurinha no StickerPackManagerModal e salvar no ChatStickerSaveToPackModal", async () => {
    const user = userEvent.setup();
    let libraryPacks: Array<Record<string, unknown>> = [];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async () => {
      return {
        data: {
          packs: libraryPacks,
          favorites: [],
          recents: [],
          received: [],
        },
      } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string) => {
      if (url.endsWith("/conversa/sticker-packs")) {
        const created = {
          id: "pack-created-1",
          workspace_id: mockWs.id,
          name: "Equipe VIP",
          slug: "equipe-vip",
          description: null,
          cover_stored_file_id: null,
          cover_media_url: null,
          sort_order: 0,
          stickers_count: 0,
          stickers: [],
          created_at: "2026-11-29T12:00:00Z",
          updated_at: "2026-11-29T12:00:00Z",
        };
        libraryPacks = [created];
        return { data: created } as never;
      }
      return { data: {} } as never;
    });

    const { rerender } = render(
      <StickerPackManagerModal open onClose={vi.fn()} workspaceId={mockWs.id} />
    );

    const newPackInput = await screen.findByLabelText("Nome do novo pacote");
    await user.type(newPackInput, "Equipe VIP");
    await user.click(screen.getByTestId("create-sticker-pack-btn"));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/sticker-packs`,
        { name: "Equipe VIP" }
      );
    });

    rerender(
      <ChatStickerSaveToPackModal
        open
        onClose={vi.fn()}
        workspaceId={mockWs.id}
        target={{
          storedFileId: "sf-rx-99",
          mediaUrl: "/api/v1/workspaces/ws-stk-1/storage/files/sf-rx-99/download",
          label: "Joinha",
        }}
      />
    );

    await screen.findByText("Equipe VIP (0)");
    await user.click(screen.getByTestId("confirm-save-sticker-to-pack-btn"));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/sticker-packs/pack-created-1/stickers/from-file`,
        expect.objectContaining({
          stored_file_id: "sf-rx-99",
        })
      );
    });
  });

  it("renderiza figurinha limpa na timeline de /crm/grupos (sem texto [sticker]) e exibe reações com nomes dos participantes", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups/grp-1/participants")) {
        return {
          data: [
            {
              jid: "5511988887777@s.whatsapp.net",
              mention_token: "5511988887777",
              phone: "5511988887777",
              display_name: "Ana Clara",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/groups/grp-1/messages")) {
        return {
          data: [
            {
              id: "msg-stk-1",
              group_id: "grp-1",
              sender_jid: "5511988887777@s.whatsapp.net",
              sender_name: "Ana Clara",
              direction: "inbound",
              message_type: "sticker",
              body: "[sticker]",
              media_url: "/api/v1/workspaces/ws-stk-1/storage/files/sf-rx-1/download",
              media_mime_type: "image/webp",
              stored_file_id: "sf-rx-1",
              external_id: "WA_GRP_STK_1",
              status: "delivered",
              reactions_json: {
                "5511988887777": {
                  emoji: "😂",
                  sender_jid: "5511988887777@s.whatsapp.net",
                  is_from_me: false,
                },
                me: {
                  emoji: "👍",
                  sender_name: "Maurício Operador",
                  is_from_me: true,
                },
              },
              created_at: "2026-11-29T15:00:00Z",
            },
          ],
        } as never;
      }
      if (url.endsWith(`/conversa/groups`)) {
        return {
          data: [
            {
              id: "grp-1",
              workspace_id: mockWs.id,
              group_jid: "120363000111@g.us",
              instance_name: "inst-1",
              subject: "Grupo Figurinhas",
              participant_count: 3,
              is_monitored: true,
              unread_count: 0,
            },
          ],
        } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        message_id: "msg-stk-1",
        external_id: "WA_GRP_STK_1",
        emoji: "",
        reactions_json: {
          "5511988887777": {
            emoji: "😂",
            sender_jid: "5511988887777@s.whatsapp.net",
            is_from_me: false,
          },
        },
      },
    } as never);

    render(<ConversaGroupsView />);

    const stickerImg = await screen.findByTestId("chat-sticker-img-msg-stk-1");
    expect(stickerImg).toBeInTheDocument();
    expect(screen.queryByText("[sticker]")).not.toBeInTheDocument();

    const reactionsBar = screen.getByTestId("chat-message-reactions-bar");
    expect(within(reactionsBar).getByText("😂")).toBeInTheDocument();
    expect(within(reactionsBar).getByText("👍")).toBeInTheDocument();

    // Abre popover de detalhes das reações e resolve o nome da participante
    await user.click(within(reactionsBar).getByText("😂"));
    const detailsPopover = await screen.findByTestId("chat-reactions-details-popover");
    expect(within(detailsPopover).getByText("Ana Clara")).toBeInTheDocument();
    expect(within(detailsPopover).getByText("Você")).toBeInTheDocument();

    // Remove a própria reação pelo botão de lixeira no popover
    await user.click(within(detailsPopover).getByLabelText("Remover minha reação"));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/groups/grp-1/messages/msg-stk-1/reactions`,
        { emoji: "" }
      );
    });

    // Verifica que ChatMessageReactionsBar standalone também lida com reação string legada
    const { container } = render(
      <ChatMessageReactionsBar reactionsJson={{ peer1: "❤️" }} isOutbound={false} />
    );
    expect(container.textContent).toContain("❤️");
  });
});
