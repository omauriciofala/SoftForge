import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockNavigate = vi.fn();

const mockWorkspace = {
  id: "ws-transcribe-1",
  name: "Workspace Áudio",
  slug: "ws-audio",
  owner_id: "user-1",
  role: "owner" as const,
  created_at: "2026-11-21T00:00:00Z",
};

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/crm/inbox",
    search: "",
    segments: ["crm", "inbox"],
    navigate: mockNavigate,
  }),
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
  }),
}));

vi.mock("@/features/auth/AuthContext", () => ({
  useOptionalAuth: () => ({
    user: { id: "user-1", name: "Maurício", email: "mauricio@example.com" },
  }),
}));

describe("Transcrição sob demanda no Inbox e nos Grupos do Conversa", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    window.localStorage.clear();
  });

  it("permite transcrever áudio sob demanda no Inbox, copiar, re-transcrever e buscar por transcrição", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/t-1/messages")) {
        return {
          data: [
            {
              id: "m-aud-1",
              thread_id: "t-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Maria Audio",
              message_type: "audio",
              body: "[audio]",
              media_url: "https://media.example.com/voz.ogg",
              media_mime_type: "audio/ogg",
              status: "delivered",
              transcription_status: "none",
              transcription_text: null,
              created_at: "2026-11-21T10:00:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/threads") && url.includes("q=")) {
        return {
          data: [
            {
              id: "t-1",
              workspace_id: mockWorkspace.id,
              channel: "whatsapp",
              contact_id: "c-1",
              contact_name: "Maria Audio",
              status: "open",
              unread_count: 0,
              ai_paused: false,
              last_message_preview: "[audio]",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/threads")) {
        return {
          data: [
            {
              id: "t-1",
              workspace_id: mockWorkspace.id,
              channel: "whatsapp",
              contact_id: "c-1",
              contact_name: "Maria Audio",
              status: "open",
              unread_count: 0,
              ai_paused: false,
              last_message_preview: "[audio]",
            },
            {
              id: "t-2",
              workspace_id: mockWorkspace.id,
              channel: "whatsapp",
              contact_id: "c-2",
              contact_name: "Carlos Texto",
              status: "open",
              unread_count: 0,
              ai_paused: false,
              last_message_preview: "Oi tudo bem",
            },
          ],
        } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string, body?: unknown) => {
      const payload = (body || {}) as { force?: boolean };
      if (url.endsWith("/conversa/threads/t-1/messages/m-aud-1/transcribe")) {
        return {
          data: {
            id: "m-aud-1",
            thread_id: "t-1",
            direction: "inbound",
            sender_type: "contact",
            sender_name: "Maria Audio",
            message_type: "audio",
            body: "[audio]",
            media_url: "https://media.example.com/voz.ogg",
            status: "delivered",
            transcription_status: "completed",
            transcription_provider: "groq",
            transcription_model: "whisper-large-v3-turbo",
            transcription_text: payload.force
              ? "Proposta aprovada para assinatura urgente"
              : "Precisamos fechar o orçamento hoje",
            created_at: "2026-11-21T10:00:00Z",
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const clipboardMock = { writeText: vi.fn().mockResolvedValue(undefined) };
    Object.defineProperty(navigator, "clipboard", {
      value: clipboardMock,
      configurable: true,
    });

    render(<ConversaInboxView />);

    const transcribeBtn = await screen.findByTestId("chat-audio-transcribe-btn");
    await user.click(transcribeBtn);

    await waitFor(() => {
      expect(screen.getByTestId("chat-audio-transcription-text")).toHaveTextContent(
        "Precisamos fechar o orçamento hoje"
      );
    });
    expect(postSpy).toHaveBeenCalledWith(
      `/api/v1/workspaces/${mockWorkspace.id}/conversa/threads/t-1/messages/m-aud-1/transcribe`,
      { force: false }
    );

    await user.click(screen.getByTestId("chat-audio-copy-transcription-btn"));
    expect(clipboardMock.writeText).toHaveBeenCalledWith("Precisamos fechar o orçamento hoje");

    await user.click(screen.getByTestId("chat-audio-retranscribe-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("chat-audio-transcription-text")).toHaveTextContent(
        "Proposta aprovada para assinatura urgente"
      );
    });
    expect(postSpy).toHaveBeenLastCalledWith(
      `/api/v1/workspaces/${mockWorkspace.id}/conversa/threads/t-1/messages/m-aud-1/transcribe`,
      { force: true }
    );

    const searchInput = screen.getByPlaceholderText(/Buscar contato/i);
    await user.type(searchInput, "assinatura urgente");

    await waitFor(() => {
      expect(screen.getAllByText("Maria Audio").length).toBeGreaterThanOrEqual(1);
      expect(screen.queryByText("Carlos Texto")).not.toBeInTheDocument();
    });
  });

  it("exibe erro conciso com atalho para /ia/provedores quando transcrição falha no Grupo", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups/g-1/messages")) {
        return {
          data: [
            {
              id: "gm-aud-1",
              group_id: "g-1",
              sender_jid: "5531999998888@s.whatsapp.net",
              sender_name: "Ana",
              direction: "inbound",
              message_type: "audio",
              body: "[audio]",
              media_url: "https://media.example.com/grp.ogg",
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
              workspace_id: mockWorkspace.id,
              group_jid: "120363000111@g.us",
              instance_name: "principal",
              subject: "Grupo Projeto X",
              participant_count: 5,
              is_monitored: true,
              unread_count: 0,
              last_message_preview: "Ana: [audio]",
            },
          ],
        } as never;
      }
      return { data: [] } as never;
    });

    vi.spyOn(AXIOS_INSTANCE, "post").mockRejectedValueOnce({
      response: {
        data: {
          detail: "Capacidade 'audio_transcription' sem provedor configurado. Configure em /ia/provedores.",
        },
      },
    });

    render(<ConversaGroupsView />);

    const transcribeBtn = await screen.findByTestId("chat-audio-transcribe-btn");
    await user.click(transcribeBtn);

    const errBanner = await screen.findByTestId("chat-audio-transcription-error");
    expect(errBanner).toHaveTextContent(/audio_transcription/i);

    await user.click(screen.getByRole("button", { name: /Configurar provedor/i }));
    expect(mockNavigate).toHaveBeenCalledWith("/ia/provedores");
  });
});
