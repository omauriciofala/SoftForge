import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChatConversationComposer } from "@/features/conversa_inbox/components/ChatConversationComposer";
import { ChatMessageComposer } from "@/features/conversa_inbox/components/ChatMessageComposer";

function setViewportWidth(width: number): void {
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: width,
  });
  window.dispatchEvent(new Event("resize"));
}

describe("6SM-RYZ — Composer Mobile estilo WhatsApp (/crm/inbox e /crm/grupos)", () => {
  const originalInnerWidth = window.innerWidth;
  const originalMediaDevices = navigator.mediaDevices;
  const originalMediaRecorder = globalThis.MediaRecorder;

  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    cleanup();
    setViewportWidth(originalInnerWidth);
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      writable: true,
      value: originalMediaDevices,
    });
    globalThis.MediaRecorder = originalMediaRecorder;
  });

  it("renderiza pílula única ([Emoji] Mensagem [+]) + botão circular dinâmico Microfone <-> Enviar no mobile (390px)", async () => {
    setViewportWidth(390);
    const user = userEvent.setup();
    const onSend = vi.fn().mockResolvedValue(true);
    const onStartVoiceRecording = vi.fn();

    render(
      <ChatMessageComposer
        entityKey="mob-thread-1"
        sending={false}
        placeholder="Digite sua mensagem (Enter envia · Shift+Enter quebra linha)..."
        onSend={onSend}
        onOpenLocalFilePicker={vi.fn()}
        onOpenStoragePicker={vi.fn()}
        onOpenContactStampPicker={vi.fn()}
        onStartVoiceRecording={onStartVoiceRecording}
      />
    );

    const pill = screen.getByTestId("mobile-chat-composer-pill");
    const textarea = screen.getByLabelText("Mensagem") as HTMLTextAreaElement;
    const emojiBtn = screen.getByTestId("composer-emoji-sticker-btn");
    const plusBtn = screen.getByTestId("composer-more-options-btn");

    expect(pill.contains(emojiBtn)).toBe(true);
    expect(pill.contains(textarea)).toBe(true);
    expect(pill.contains(plusBtn)).toBe(true);
    expect(textarea.placeholder).toBe("Mensagem");
    expect(textarea.className).toContain("text-base");
    expect(textarea.className).toContain("max-h-[120px]");

    // Campo vazio -> botão circular é Microfone
    const micBtn = screen.getByTestId("mobile-chat-composer-action-btn");
    expect(micBtn.getAttribute("aria-label")).toBe("Gravar nota de voz");
    expect(micBtn.getAttribute("type")).toBe("button");
    expect(pill.contains(micBtn)).toBe(false);

    await user.click(micBtn);
    expect(onStartVoiceRecording).toHaveBeenCalledTimes(1);

    // Ao digitar, Enter quebra linha no mobile e botão vira Enviar
    await user.type(textarea, "Oi linha 1{enter}Linha 2");
    expect(onSend).not.toHaveBeenCalled();
    expect(textarea.value).toBe("Oi linha 1\nLinha 2");

    const sendBtn = screen.getByTestId("mobile-chat-composer-action-btn");
    expect(sendBtn.getAttribute("aria-label")).toBe("Enviar mensagem");
    expect(sendBtn.getAttribute("type")).toBe("submit");

    await user.click(sendBtn);
    await waitFor(() => {
      expect(onSend).toHaveBeenCalledWith("Oi linha 1\nLinha 2");
    });

    // Após enviar e limpar, botão circular retorna para Microfone
    await waitFor(() => {
      expect(
        screen.getByTestId("mobile-chat-composer-action-btn").getAttribute("aria-label")
      ).toBe("Gravar nota de voz");
    });
  });

  it("abre barra de anexos (+) e popover de emojis ancorados à largura útil sem corte lateral no mobile", async () => {
    setViewportWidth(360);
    const user = userEvent.setup();

    render(
      <ChatMessageComposer
        entityKey="mob-thread-2"
        sending={false}
        placeholder="Placeholder desktop..."
        onSend={vi.fn().mockResolvedValue(true)}
        onOpenLocalFilePicker={vi.fn()}
        onOpenStoragePicker={vi.fn()}
        onOpenContactStampPicker={vi.fn()}
        onStartVoiceRecording={vi.fn()}
      />
    );

    await user.click(screen.getByTestId("composer-more-options-btn"));
    const toolbar = screen.getByTestId("composer-more-options-bar");
    expect(toolbar.className).toContain("inset-x-0");
    expect(toolbar.className).toContain("w-full");

    await user.click(screen.getByTestId("composer-emoji-sticker-btn"));
    const popover = screen.getByTestId("chat-emoji-sticker-popover");
    expect(popover.className).toContain("max-md:w-full");
    expect(popover.className).toContain("max-md:left-0");
    expect(popover.className).toContain("max-md:right-0");
  });

  it("exibe barra compacta de gravação de áudio em 1 linha no mobile dentro do ChatConversationComposer", async () => {
    setViewportWidth(390);
    const user = userEvent.setup();
    const stopTrackMock = vi.fn();

    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      writable: true,
      value: {
        getUserMedia: vi.fn().mockResolvedValue({
          getTracks: () => [{ stop: stopTrackMock }],
        }),
      },
    });

    class MockMediaRecorder {
      state = "inactive";
      mimeType = "audio/ogg; codecs=opus";
      stream: MediaStream;
      ondataavailable: ((ev: { data: Blob }) => void) | null = null;
      onstop: (() => void) | null = null;
      constructor(stream: MediaStream) {
        this.stream = stream;
      }
      start() {
        this.state = "recording";
      }
      stop() {
        this.state = "inactive";
        this.onstop?.();
      }
    }
    globalThis.MediaRecorder = MockMediaRecorder as unknown as typeof MediaRecorder;

    render(
      <ChatConversationComposer
        workspaceId="ws-1"
        entityKey="mob-rec-1"
        postMessagesUrl="/api/v1/workspaces/ws-1/conversa/threads/mob-rec-1/messages"
      />
    );

    await act(async () => {
      await user.click(screen.getByRole("button", { name: "Gravar nota de voz" }));
    });

    const recBar = await screen.findByTestId("mobile-voice-recording-bar");
    expect(recBar).toBeTruthy();
    expect(screen.getByRole("button", { name: "Cancelar gravação" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Enviar áudio" })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Cancelar gravação" }));
    expect(screen.queryByTestId("mobile-voice-recording-bar")).toBeNull();
    expect(stopTrackMock).toHaveBeenCalled();
  });

  it("preserva layout e Enter enviando no desktop (1024px) sem regressão", async () => {
    setViewportWidth(1024);
    const user = userEvent.setup();
    const onSend = vi.fn().mockResolvedValue(true);

    render(
      <ChatMessageComposer
        entityKey="desk-thread-1"
        sending={false}
        placeholder="Digite sua mensagem (Enter envia · Shift+Enter quebra linha)..."
        onSend={onSend}
        onOpenLocalFilePicker={vi.fn()}
        onOpenStoragePicker={vi.fn()}
        onStartVoiceRecording={vi.fn()}
      />
    );

    expect(screen.queryByTestId("mobile-chat-composer-pill")).toBeNull();
    const textarea = screen.getByLabelText("Mensagem") as HTMLTextAreaElement;
    expect(textarea.placeholder).toContain("Enter envia");
    expect(screen.getByRole("button", { name: "Enviar" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Gravar nota de voz" })).toBeTruthy();

    await user.type(textarea, "Mensagem desktop{enter}");
    await waitFor(() => {
      expect(onSend).toHaveBeenCalledWith("Mensagem desktop");
    });
  });
});
