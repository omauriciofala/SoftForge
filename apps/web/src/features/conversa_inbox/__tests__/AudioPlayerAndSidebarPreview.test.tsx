// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChatGalleryModal } from "@/components/ui/chat-gallery-modal";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { ChatAttachmentPreviewStage } from "@/features/conversa_inbox/components/ChatAttachmentPreviewStage";
import {
  ChatAudioPlayer,
  isAudioMessageHeard,
} from "@/features/conversa_inbox/components/ChatAudioPlayer";
import { buildFriendlyMediaFilename } from "@/features/conversa_inbox/components/chatMediaPresentation";
import { AXIOS_INSTANCE } from "@/lib/api-client";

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
        created_at: "2026-11-21T00:00:00Z",
      },
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn(),
      updateUser: vi.fn(),
    }),
  };
});

const mockWs = {
  id: "ws-audio-1",
  name: "Workspace Áudio",
  slug: "ws-audio",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-21T00:00:00Z",
};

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
    pathname: "/crm/inbox",
    search: "",
    segments: ["crm", "inbox"],
    navigate: vi.fn(),
  }),
}));

describe("BEJ-LK7 — Player de áudio sem kebab, Baixar no menu de seta e ícones na barra lateral", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    Element.prototype.scrollIntoView = vi.fn();
    vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (
      this: HTMLMediaElement
    ) {
      Object.defineProperty(this, "paused", { configurable: true, value: false });
      this.dispatchEvent(new Event("play"));
      return Promise.resolve();
    });
    vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(function (
      this: HTMLMediaElement
    ) {
      Object.defineProperty(this, "paused", { configurable: true, value: true });
      this.dispatchEvent(new Event("pause"));
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("renderiza player sem atributo controls, alterna Play/Pause, cicla 1x/1,5x/2x, faz seek, responde atalhos e persiste áudio ouvido", async () => {
    const user = userEvent.setup();
    const { container } = render(
      <div>
        <ChatAudioPlayer
          messageId="audio-in-1"
          src="https://media.example.com/voz-1.ogg"
          direction="inbound"
        />
        <ChatAudioPlayer
          messageId="audio-out-1"
          src="https://media.example.com/voz-2.ogg"
          direction="outbound"
        />
      </div>
    );

    const audios = container.querySelectorAll("audio");
    expect(audios).toHaveLength(2);
    audios.forEach((audioEl) => {
      expect(audioEl.hasAttribute("controls")).toBe(false);
    });

    const players = screen.getAllByTestId("chat-audio-player");
    const inboundPlayer = players[0];
    const outboundPlayer = players[1];
    const inboundAudio = audios[0];

    // Inbound começa não ouvido, outbound já inicia ouvido
    expect(inboundPlayer).toHaveAttribute("data-heard", "false");
    expect(within(inboundPlayer).getByTestId("chat-audio-unheard-dot")).toBeInTheDocument();
    expect(outboundPlayer).toHaveAttribute("data-heard", "true");
    expect(within(outboundPlayer).queryByTestId("chat-audio-unheard-dot")).not.toBeInTheDocument();

    // Pílula individual inicia em 1x e cicla 1x -> 1,5x -> 2x -> 1x
    const inboundSpeedBtn = within(inboundPlayer).getByTestId("chat-audio-speed-btn");
    const outboundSpeedBtn = within(outboundPlayer).getByTestId("chat-audio-speed-btn");
    expect(inboundSpeedBtn).toHaveTextContent("1x");
    expect(outboundSpeedBtn).toHaveTextContent("1x");

    await user.click(inboundSpeedBtn);
    expect(inboundSpeedBtn).toHaveTextContent("1,5x");
    expect(inboundAudio.playbackRate).toBe(1.5);
    expect(outboundSpeedBtn).toHaveTextContent("1x");

    await user.click(inboundSpeedBtn);
    expect(inboundSpeedBtn).toHaveTextContent("2x");
    expect(inboundAudio.playbackRate).toBe(2);

    await user.click(inboundSpeedBtn);
    expect(inboundSpeedBtn).toHaveTextContent("1x");

    // Define duração simulada para testar seek na waveform e atalhos
    Object.defineProperty(inboundAudio, "duration", { configurable: true, value: 40 });
    fireEvent(inboundAudio, new Event("durationchange"));
    expect(within(inboundPlayer).getByText("0:40")).toBeInTheDocument();

    // Play marca áudio como ouvido e persiste em localStorage
    const playBtn = within(inboundPlayer).getByTestId("chat-audio-play-btn");
    await user.click(playBtn);
    expect(inboundPlayer).toHaveAttribute("data-heard", "true");
    expect(isAudioMessageHeard("audio-in-1")).toBe(true);
    expect(within(inboundPlayer).queryByTestId("chat-audio-unheard-dot")).not.toBeInTheDocument();

    // Atalho Space pausa/retoma
    inboundPlayer.focus();
    fireEvent.keyDown(inboundPlayer, { key: " ", code: "Space" });
    expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled();

    // Atalhos ArrowRight (+5s) e ArrowLeft (-5s)
    inboundAudio.currentTime = 10;
    fireEvent.keyDown(inboundPlayer, { key: "ArrowRight" });
    expect(inboundAudio.currentTime).toBe(15);
    fireEvent.keyDown(inboundPlayer, { key: "ArrowLeft" });
    expect(inboundAudio.currentTime).toBe(10);

    // Seek por clique na waveform (50% de 40s = 20s)
    const waveform = within(inboundPlayer).getByTestId("chat-audio-waveform");
    vi.spyOn(waveform, "getBoundingClientRect").mockReturnValue({
      x: 0,
      y: 0,
      left: 0,
      top: 0,
      right: 100,
      bottom: 24,
      width: 100,
      height: 24,
      toJSON: () => ({}),
    });
    fireEvent.click(waveform, { clientX: 50 });
    expect(inboundAudio.currentTime).toBe(20);
  });

  it("reproduz sequencialmente áudios do mesmo remetente herdando velocidade, interrompe em texto/outro remetente e baixa mídias com nome amigável em /crm/inbox", async () => {
    const user = userEvent.setup();

    const createdUrls: string[] = [];
    const originalCreateObjUrl = URL.createObjectURL;
    const originalRevokeObjUrl = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => {
      const u = `blob:softforge-test-${createdUrls.length + 1}`;
      createdUrls.push(u);
      return u;
    });
    URL.revokeObjectURL = vi.fn();

    const anchorClickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {});
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValue({
        ok: true,
        status: 200,
        blob: async () => new Blob(["audio-bytes"], { type: "audio/ogg" }),
      } as unknown as Response);

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/th-1/messages")) {
        return {
          data: [
            {
              id: "m-aud-1",
              thread_id: "th-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Maria Silva",
              message_type: "audio",
              body: "[audio]",
              media_url: "/api/v1/storage/files/f-aud-1/download",
              media_mime_type: "audio/ogg; codecs=opus",
              media_filename: null,
              status: "read",
              created_at: "2026-11-21T14:30:00Z",
            },
            {
              id: "m-aud-2",
              thread_id: "th-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Maria Silva",
              message_type: "audio",
              body: "[audio]",
              media_url: "https://media.example.com/voz-2.mp3",
              media_mime_type: "audio/mpeg",
              media_filename: "voz-2.mp3",
              status: "read",
              created_at: "2026-11-21T14:31:00Z",
            },
            {
              id: "m-txt-1",
              thread_id: "th-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Maria Silva",
              message_type: "text",
              body: "Texto no meio que interrompe sequência",
              status: "read",
              created_at: "2026-11-21T14:32:00Z",
            },
            {
              id: "m-aud-3",
              thread_id: "th-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Maria Silva",
              message_type: "audio",
              body: "[audio]",
              media_url: "https://media.example.com/voz-3.ogg",
              media_mime_type: "audio/ogg",
              status: "read",
              created_at: "2026-11-21T14:33:00Z",
            },
            {
              id: "m-img-1",
              thread_id: "th-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Maria Silva",
              message_type: "image",
              body: "[image]",
              media_url: "https://media.example.com/foto-obra.png",
              media_mime_type: "image/png",
              status: "read",
              created_at: "2026-11-21T14:34:00Z",
            },
            {
              id: "m-del-1",
              thread_id: "th-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Maria Silva",
              message_type: "image",
              body: "[image]",
              media_url: "https://media.example.com/removida.jpg",
              media_deleted: true,
              status: "read",
              created_at: "2026-11-21T14:35:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/threads")) {
        return {
          data: [
            {
              id: "th-1",
              code: "CNV-01",
              workspace_id: mockWs.id,
              contact_id: "ct-1",
              contact_name: "Maria Silva",
              contact_wa_identity: "5531999111111",
              contact_phone: "5531999111111",
              channel: "whatsapp",
              status: "open",
              unread_count: 1,
              is_test: false,
              ai_paused: false,
              window_open: true,
              last_message_at: "2026-11-21T14:35:00Z",
              last_message_preview: "[audio]",
            },
            {
              id: "th-2",
              code: "CNV-02",
              workspace_id: mockWs.id,
              contact_id: "ct-2",
              contact_name: "João Foto",
              contact_wa_identity: "5531999222222",
              contact_phone: "5531999222222",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              last_message_at: "2026-11-21T14:00:00Z",
              last_message_preview: "[image]",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/contacts/ct-1")) {
        return {
          data: {
            id: "ct-1",
            name: "Maria Silva",
            phone: "5531999111111",
            wa_identity: "5531999111111",
            channel: "whatsapp",
            ficha: {},
          },
        } as never;
      }
      return { data: [] } as never;
    });

    const { container } = render(<ConversaInboxView />);

    await waitFor(() => {
      expect(screen.getAllByTestId("chat-audio-player")).toHaveLength(3);
    });

    // Zero <audio controls>
    container.querySelectorAll("audio").forEach((el) => {
      expect(el.hasAttribute("controls")).toBe(false);
    });

    // Barra lateral exibe 'Mensagem de voz' e 'Foto' sem colchetes crus
    expect(screen.getByText("Mensagem de voz")).toBeInTheDocument();
    expect(screen.getByText("Foto")).toBeInTheDocument();
    expect(screen.queryByText("[audio]")).not.toBeInTheDocument();
    expect(screen.queryByText("[image]")).not.toBeInTheDocument();

    // Auto-play sequencial: coloca áudio 1 em 2x e dispara ended -> áudio 2 inicia em 2x
    const players = screen.getAllByTestId("chat-audio-player");
    const audios = container.querySelectorAll("audio");
    const speed1 = within(players[0]).getByTestId("chat-audio-speed-btn");
    const speed2 = within(players[1]).getByTestId("chat-audio-speed-btn");
    const speed3 = within(players[2]).getByTestId("chat-audio-speed-btn");

    await user.click(speed1); // 1,5x
    await user.click(speed1); // 2x
    expect(speed1).toHaveTextContent("2x");
    expect(speed2).toHaveTextContent("1x");

    fireEvent(audios[0], new Event("ended"));
    await waitFor(() => {
      expect(speed2).toHaveTextContent("2x");
      expect(audios[1].playbackRate).toBe(2);
    });

    // Ao encerrar áudio 2, texto no meio interrompe sequência -> áudio 3 não toca e segue em 1x
    const playCallsBeforeEnd2 = vi.mocked(HTMLMediaElement.prototype.play).mock.calls.length;
    fireEvent(audios[1], new Event("ended"));
    expect(vi.mocked(HTMLMediaElement.prototype.play).mock.calls.length).toBe(
      playCallsBeforeEnd2
    );
    expect(speed3).toHaveTextContent("1x");

    // Menu de seta (▾): áudio tem Baixar e texto/mídia deletada não têm
    const menuBtns = screen.getAllByTestId("chat-bubble-menu-btn");
    // menuBtns[0] = m-aud-1, menuBtns[2] = m-txt-1, menuBtns[5] = m-del-1
    await user.click(menuBtns[0]);
    const downloadAction = screen.getByTestId("chat-bubble-download-action");
    expect(downloadAction).toHaveTextContent("Baixar");
    await user.click(downloadAction);

    await waitFor(() => {
      expect(fetchSpy).toHaveBeenCalled();
      expect(anchorClickSpy).toHaveBeenCalled();
    });

    // Texto não possui Baixar
    await user.click(menuBtns[2]);
    expect(screen.queryByTestId("chat-bubble-download-action")).not.toBeInTheDocument();

    // Mídia deletada não possui Baixar
    await user.click(menuBtns[5]);
    expect(screen.queryByTestId("chat-bubble-download-action")).not.toBeInTheDocument();

    // Busca lateral por termo amigável "mensagem de voz" filtra corretamente
    const searchInput = screen.getByPlaceholderText(/Buscar contato/i);
    await user.type(searchInput, "mensagem de voz");
    expect(screen.getAllByText("Maria Silva").length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("João Foto")).not.toBeInTheDocument();

    // Validação direta do helper de nome amigável preservando extensão real
    expect(
      buildFriendlyMediaFilename({
        mediaType: "audio",
        contactName: "Maria Silva",
        createdAt: "2026-11-21T14:30:00Z",
        mediaMimeType: "audio/ogg; codecs=opus",
        mediaUrl: "/api/v1/storage/files/123/download",
      })
    ).toMatch(/^audio-maria-silva-\d{4}-\d{2}-\d{2}-\d{4}\.ogg$/);

    expect(
      buildFriendlyMediaFilename({
        mediaType: "document",
        contactName: "Maria Silva",
        mediaFilename: "Contrato Social.pdf",
      })
    ).toBe("contrato-social.pdf");

    URL.createObjectURL = originalCreateObjUrl;
    URL.revokeObjectURL = originalRevokeObjUrl;
  });

  it("exibe prefixo de remetente + ícone + 'Mensagem de voz' e outras mídias na barra lateral de /crm/grupos sem colchetes crus", async () => {
    const user = userEvent.setup();
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups/g-1/messages")) {
        return {
          data: [
            {
              id: "gm-1",
              group_id: "g-1",
              sender_jid: "5531988887777@s.whatsapp.net",
              sender_name: "Carlos",
              direction: "inbound",
              message_type: "audio",
              body: "[audio]",
              media_url: "https://media.example.com/grp-voz.ogg",
              media_mime_type: "audio/ogg",
              created_at: "2026-11-21T10:00:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/groups")) {
        return {
          data: [
            {
              id: "g-1",
              workspace_id: mockWs.id,
              group_jid: "120363000111@g.us",
              instance_name: "principal",
              subject: "Grupo Engenharia",
              participant_count: 5,
              is_monitored: true,
              unread_count: 1,
              last_message_at: "2026-11-21T10:00:00Z",
              last_message_preview: "Carlos: [audio]",
            },
            {
              id: "g-2",
              workspace_id: mockWs.id,
              group_jid: "120363000222@g.us",
              instance_name: "principal",
              subject: "Grupo Documentos",
              participant_count: 3,
              is_monitored: true,
              unread_count: 0,
              last_message_at: "2026-11-21T09:00:00Z",
              last_message_preview: "Ana: [document]",
            },
            {
              id: "g-3",
              workspace_id: mockWs.id,
              group_jid: "120363000333@g.us",
              instance_name: "principal",
              subject: "Grupo Vídeos",
              participant_count: 2,
              is_monitored: true,
              unread_count: 0,
              last_message_at: "2026-11-21T08:00:00Z",
              last_message_preview: "[sticker]",
            },
          ],
        } as never;
      }
      return { data: [] } as never;
    });

    const { container } = render(<ConversaGroupsView />);

    await waitFor(() => {
      expect(screen.getByText("Carlos:")).toBeInTheDocument();
      expect(screen.getByText("Mensagem de voz")).toBeInTheDocument();
      expect(screen.getByText("Ana:")).toBeInTheDocument();
      expect(screen.getByText("Documento")).toBeInTheDocument();
      expect(screen.getByText("Figurinha")).toBeInTheDocument();
    });

    expect(screen.queryByText(/\[audio\]/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/\[document\]/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/\[sticker\]/i)).not.toBeInTheDocument();

    // Player no grupo sem controls
    const audioEl = container.querySelector("audio");
    expect(audioEl).not.toBeNull();
    expect(audioEl?.hasAttribute("controls")).toBe(false);

    // Busca por "áudio" encontra Grupo Engenharia
    const searchInput = screen.getByPlaceholderText(/Buscar assunto, JID ou instância/i);
    await user.type(searchInput, "áudio");
    expect(screen.getAllByText("Grupo Engenharia").length).toBeGreaterThanOrEqual(1);
    expect(screen.queryByText("Grupo Documentos")).not.toBeInTheDocument();
  });

  it("usa ChatAudioPlayer sem controls na Galeria de Áudios e no palco de pré-envio de anexos", () => {
    const { container: galleryContainer } = render(
      <ChatGalleryModal
        open={true}
        initialTab="audios"
        mediaItems={[]}
        audioItems={[
          {
            messageId: "gal-a1",
            url: "https://media.example.com/gal-1.ogg",
            fileName: "gal-1.ogg",
            mimeType: "audio/ogg",
            senderName: "Cliente",
            createdAt: "2026-11-21T10:00:00Z",
          },
        ]}
        docItems={[]}
        linkItems={[]}
        onClose={vi.fn()}
        onSelectMedia={vi.fn()}
      />
    );
    const galleryAudio = galleryContainer.querySelector("audio");
    expect(galleryAudio).not.toBeNull();
    expect(galleryAudio?.hasAttribute("controls")).toBe(false);

    const { container: stageContainer } = render(
      <ChatAttachmentPreviewStage
        items={[
          {
            id: "att-1",
            name: "gravacao.ogg",
            mediaType: "audio",
            mimeType: "audio/ogg",
            previewUrl: "data:audio/ogg;base64,T2dnUw==",
            sizeBytes: 1024,
            caption: "",
          },
        ]}
        activeIndex={0}
        sending={false}
        onSelectIndex={vi.fn()}
        onUpdateCaption={vi.fn()}
        onRemoveItem={vi.fn()}
        onCancelAll={vi.fn()}
        onAddLocalFiles={vi.fn()}
        onAddStorageFile={vi.fn()}
        onSendAll={vi.fn()}
      />
    );
    const stageAudio = stageContainer.querySelector("audio");
    expect(stageAudio).not.toBeNull();
    expect(stageAudio?.hasAttribute("controls")).toBe(false);
  });
});
