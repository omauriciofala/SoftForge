import { cleanup, fireEvent, render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { EXCLUSIVE_MEDIA_CHANNEL_NAME } from "@/features/conversa_inbox/components/exclusiveMediaPlayback";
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
        created_at: "2026-11-20T00:00:00Z",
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
  id: "ws-media-1",
  name: "Workspace Mídia Exclusiva",
  slug: "ws-media",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-20T00:00:00Z",
};

const mockNavigate = vi.fn();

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
    navigate: mockNavigate,
  }),
}));

describe("Reprodução exclusiva de áudio e vídeo no App Conversa", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    cleanup();
  });

  it("/crm/inbox: tocar outro áudio ou vídeo pausa a mídia anterior mantendo currentTime", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/th-media-1/messages")) {
        return {
          data: [
            {
              id: "msg-a1",
              thread_id: "th-media-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Cliente Mídia",
              message_type: "audio",
              body: "",
              media_url: "https://media.example.com/audio-1.ogg",
              status: "read",
              created_at: "2026-11-20T10:00:00Z",
            },
            {
              id: "msg-a2",
              thread_id: "th-media-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Cliente Mídia",
              message_type: "audio",
              body: "",
              media_url: "https://media.example.com/audio-2.ogg",
              status: "read",
              created_at: "2026-11-20T10:05:00Z",
            },
            {
              id: "msg-v1",
              thread_id: "th-media-1",
              direction: "outbound",
              sender_type: "operator",
              sender_name: "Operador",
              message_type: "video",
              body: "",
              media_url: "https://media.example.com/video-1.mp4",
              status: "sent",
              created_at: "2026-11-20T10:10:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/threads")) {
        return {
          data: [
            {
              id: "th-media-1",
              code: "CNV-MM01",
              workspace_id: mockWs.id,
              contact_id: "ct-media-1",
              contact_name: "Cliente Mídia",
              contact_wa_identity: "5531999112233",
              contact_phone: "5531999112233",
              channel: "whatsapp",
              status: "open",
              ai_paused: false,
              unread_count: 0,
              last_message_at: "2026-11-20T10:10:00Z",
              started_at: "2026-11-20T10:00:00Z",
              closed_at: null,
              window_open: true,
            },
          ],
        };
      }
      if (url.includes("/conversa/contacts/ct-media-1")) {
        return {
          data: {
            id: "ct-media-1",
            name: "Cliente Mídia",
            name_source: "manual",
            phone: "5531999112233",
            wa_identity: "5531999112233",
            channel: "whatsapp",
            ficha: {},
          },
        };
      }
      return { data: [] };
    });

    const { container } = render(<ConversaInboxView />);

    await waitFor(() => {
      expect(container.querySelectorAll("audio")).toHaveLength(2);
      expect(container.querySelectorAll("video")).toHaveLength(1);
    });

    const audios = Array.from(container.querySelectorAll("audio"));
    const videos = Array.from(container.querySelectorAll("video"));
    const audio1 = audios[0];
    const audio2 = audios[1];
    const video1 = videos[0];

    const audio1PauseSpy = vi.spyOn(audio1, "pause").mockImplementation(() => {});
    const audio2PauseSpy = vi.spyOn(audio2, "pause").mockImplementation(() => {});
    const video1PauseSpy = vi.spyOn(video1, "pause").mockImplementation(() => {});

    audio1.currentTime = 37.5;
    audio2.currentTime = 12.2;
    video1.currentTime = 8.4;

    fireEvent.play(audio1);
    expect(audio1PauseSpy).not.toHaveBeenCalled();

    // Tocar áudio 2 pausa áudio 1 na posição atual
    fireEvent.play(audio2);
    expect(audio1PauseSpy).toHaveBeenCalledTimes(1);
    expect(audio1.currentTime).toBe(37.5);
    expect(audio2PauseSpy).not.toHaveBeenCalled();

    // Tocar vídeo 1 pausa áudio 2 na posição atual (exclusividade áudio -> vídeo)
    fireEvent.play(video1);
    expect(audio2PauseSpy).toHaveBeenCalledTimes(1);
    expect(audio2.currentTime).toBe(12.2);
    expect(video1PauseSpy).not.toHaveBeenCalled();

    // Retomar áudio 1 pausa vídeo 1 na posição atual (exclusividade vídeo -> áudio)
    fireEvent.play(audio1);
    expect(video1PauseSpy).toHaveBeenCalledTimes(1);
    expect(video1.currentTime).toBe(8.4);
    expect(audio1PauseSpy).toHaveBeenCalledTimes(1);
  });

  it("/crm/grupos: tocar outro vídeo pausa o vídeo anterior e áudio pausa vídeo preservando currentTime", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups/grp-media-1/messages")) {
        return {
          data: [
            {
              id: "gm-v1",
              group_id: "grp-media-1",
              sender_jid: "5531977776666@s.whatsapp.net",
              sender_name: "Carlos Técnico",
              direction: "inbound",
              message_type: "video",
              body: "",
              media_url: "https://media.example.com/grp-video-1.mp4",
              created_at: "2026-11-20T10:00:00Z",
            },
            {
              id: "gm-v2",
              group_id: "grp-media-1",
              sender_jid: "5531977776666@s.whatsapp.net",
              sender_name: "Carlos Técnico",
              direction: "inbound",
              message_type: "video",
              body: "",
              media_url: "https://media.example.com/grp-video-2.mp4",
              created_at: "2026-11-20T10:15:00Z",
            },
            {
              id: "gm-a1",
              group_id: "grp-media-1",
              sender_jid: "5531977776666@s.whatsapp.net",
              sender_name: "Carlos Técnico",
              direction: "inbound",
              message_type: "audio",
              body: "",
              media_url: "https://media.example.com/grp-audio-1.ogg",
              created_at: "2026-11-20T10:30:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/groups/grp-media-1/participants")) {
        return { data: [] };
      }
      if (url.includes("/conversa/groups")) {
        return {
          data: [
            {
              id: "grp-media-1",
              workspace_id: mockWs.id,
              group_jid: "120363999111222@g.us",
              instance_name: "mol",
              subject: "Grupo Obra Mídia",
              description: null,
              participant_count: 3,
              is_monitored: true,
              unread_count: 0,
              last_message_at: "2026-11-20T10:30:00Z",
              last_message_preview: "Áudio",
            },
          ],
        };
      }
      return { data: [] };
    });

    const { container } = render(<ConversaGroupsView />);

    await waitFor(() => {
      expect(container.querySelectorAll("video")).toHaveLength(2);
      expect(container.querySelectorAll("audio")).toHaveLength(1);
    });

    const videos = Array.from(container.querySelectorAll("video"));
    const audios = Array.from(container.querySelectorAll("audio"));
    const video1 = videos[0];
    const video2 = videos[1];
    const audio1 = audios[0];

    const video1PauseSpy = vi.spyOn(video1, "pause").mockImplementation(() => {});
    const video2PauseSpy = vi.spyOn(video2, "pause").mockImplementation(() => {});
    const audio1PauseSpy = vi.spyOn(audio1, "pause").mockImplementation(() => {});

    video1.currentTime = 21.3;
    video2.currentTime = 5.7;

    fireEvent.play(video1);
    fireEvent.play(video2);

    expect(video1PauseSpy).toHaveBeenCalledTimes(1);
    expect(video1.currentTime).toBe(21.3);

    fireEvent.play(audio1);

    expect(video2PauseSpy).toHaveBeenCalledTimes(1);
    expect(video2.currentTime).toBe(5.7);
    expect(audio1PauseSpy).not.toHaveBeenCalled();
  });

  it("ignora miniatura decorativa muda (<video muted> sem controls) e pausa mídia ativa via BroadcastChannel de outra aba", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/th-bc-1/messages")) {
        return {
          data: [
            {
              id: "msg-bc-a1",
              thread_id: "th-bc-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Cliente Canal",
              message_type: "audio",
              body: "",
              media_url: "https://media.example.com/bc-audio-1.ogg",
              status: "read",
              created_at: "2026-11-20T10:00:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/threads")) {
        return {
          data: [
            {
              id: "th-bc-1",
              code: "CNV-BC01",
              workspace_id: mockWs.id,
              contact_id: "ct-bc-1",
              contact_name: "Cliente Canal",
              contact_wa_identity: "5531999110000",
              contact_phone: "5531999110000",
              channel: "whatsapp",
              status: "open",
              ai_paused: false,
              unread_count: 0,
              last_message_at: "2026-11-20T10:00:00Z",
              started_at: "2026-11-20T10:00:00Z",
              closed_at: null,
              window_open: true,
            },
          ],
        };
      }
      if (url.includes("/conversa/contacts/ct-bc-1")) {
        return {
          data: {
            id: "ct-bc-1",
            name: "Cliente Canal",
            name_source: "manual",
            phone: "5531999110000",
            wa_identity: "5531999110000",
            channel: "whatsapp",
            ficha: {},
          },
        };
      }
      return { data: [] };
    });

    const { container } = render(<ConversaInboxView />);

    await waitFor(() => {
      expect(container.querySelectorAll("audio")).toHaveLength(1);
    });

    const audio1 = container.querySelector("audio") as HTMLAudioElement;
    const audio1PauseSpy = vi.spyOn(audio1, "pause").mockImplementation(() => {});
    audio1.currentTime = 19;

    fireEvent.play(audio1);

    // Miniatura decorativa muda sem controls não deve interromper o áudio ativo
    const decorativeThumb = document.createElement("video");
    decorativeThumb.muted = true;
    decorativeThumb.controls = false;
    container.appendChild(decorativeThumb);
    fireEvent.play(decorativeThumb);
    expect(audio1PauseSpy).not.toHaveBeenCalled();

    // Mensagem vinda de outra aba via BroadcastChannel deve pausar mantendo currentTime
    const externalTabChannel = new BroadcastChannel(EXCLUSIVE_MEDIA_CHANNEL_NAME);
    try {
      externalTabChannel.postMessage({
        type: "SOFTFORGE_EXCLUSIVE_MEDIA_PLAY",
        tabId: "other-browser-tab",
      });

      await waitFor(() => {
        expect(audio1PauseSpy).toHaveBeenCalledTimes(1);
      });
      expect(audio1.currentTime).toBe(19);
    } finally {
      externalTabChannel.close();
    }
  });
});
