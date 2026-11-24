import React, { useRef } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ChatComposer,
  applySeamlessAutoGrow,
  clearChatComposerDrafts,
} from "@/components/ui/chat-composer";
import {
  ChatDateDivider,
  ChatFeed,
  ChatFeedBubble,
  ChatFontAccessibilityControl,
  type ChatFeedHandle,
  buildFirstMessageIdByDayMap,
} from "@/components/ui/chat-feed";
import { resetChatFontSize } from "@/components/ui/chat-accessibility";

describe("Primitivos Canônicos <ChatFeed />, <ChatFeedBubble /> e <ChatComposer />", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    resetChatFontSize();
    clearChatComposerDrafts();
  });

  afterEach(() => {
    cleanup();
  });

  it("renderiza divisor diário, bolha pastel (outbound) / card (inbound), salto por carimbo e escala --sf-chat-font-size", () => {
    const scrollIntoViewMock = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoViewMock as unknown as (
      arg?: boolean | ScrollIntoViewOptions
    ) => void;

    const msgs = [
      {
        id: "m-1",
        role: "user" as const,
        content: "Primeira pergunta do dia",
        created_at: new Date(2026, 10, 20, 9, 0, 0).toISOString(),
      },
      {
        id: "m-2",
        role: "assistant" as const,
        content: "Segunda mensagem no mesmo dia",
        created_at: new Date(2026, 10, 20, 10, 15, 0).toISOString(),
      },
    ];
    const firstByDay = buildFirstMessageIdByDayMap(msgs);
    const dayKey = Object.keys(Object.fromEntries(firstByDay))[0];

    const Harness: React.FC = () => {
      const feedRef = useRef<ChatFeedHandle>(null);
      return (
        <div className="flex flex-col h-[400px]">
          <ChatFontAccessibilityControl />
          <ChatFeed ref={feedRef} scrollKey="harness-1" followTrigger={msgs.length}>
            <ChatDateDivider isoDate={msgs[0].created_at} />
            {msgs.map((m) => (
              <ChatFeedBubble
                key={m.id}
                messageId={m.id}
                testId={`bubble-${m.id}`}
                surface={m.role === "user" ? "outbound" : "inbound"}
                timestamp={m.created_at}
                firstDayMessageId={firstByDay.get(dayKey)}
                onJumpToFirstOfDay={(id) => feedRef.current?.jumpToMessage(id)}
                footerLeft={m.role === "assistant" ? <span>OpenRouter · gpt-4o-mini</span> : undefined}
              >
                <p>{m.content}</p>
              </ChatFeedBubble>
            ))}
          </ChatFeed>
        </div>
      );
    };

    render(<Harness />);

    expect(screen.getByTestId("chat-date-divider")).toBeInTheDocument();

    const outboundSurface = screen.getByTestId("bubble-m-1").firstElementChild as HTMLElement;
    expect(outboundSurface.className).toContain("bg-primary/10");
    expect(outboundSurface.className).not.toMatch(/(^|\s)bg-primary(\s|$)/);

    const inboundSurface = screen.getByTestId("bubble-m-2").firstElementChild as HTMLElement;
    expect(inboundSurface.className).toContain("bg-card");

    const feedEl = screen.getByTestId("chat-feed-scroll-container");
    expect(feedEl.style.getPropertyValue("--sf-chat-font-size")).toBe("13px");

    fireEvent.click(screen.getByTestId("chat-font-increase-btn"));
    expect(feedEl.style.getPropertyValue("--sf-chat-font-size")).toBe("14px");

    fireEvent.click(screen.getByTestId("chat-font-decrease-btn"));
    expect(feedEl.style.getPropertyValue("--sf-chat-font-size")).toBe("13px");

    fireEvent.click(screen.getByTestId("chat-font-increase-btn"));
    fireEvent.click(screen.getByTestId("chat-font-reset-btn"));
    expect(feedEl.style.getPropertyValue("--sf-chat-font-size")).toBe("13px");

    const secondBubble = screen.getByTestId("bubble-m-2");
    const tsBtn = secondBubble.querySelector('[data-testid="chat-bubble-timestamp-btn"]') as HTMLElement;
    fireEvent.click(tsBtn);

    expect(scrollIntoViewMock).toHaveBeenCalledWith({
      behavior: "smooth",
      block: "center",
    });
    expect(outboundSurface.className).toContain("ring-2");
  });

  it("preserva scroll ao ler histórico acima e exibe botão 'Ir para o final'", () => {
    const { rerender } = render(
      <div className="flex flex-col h-[400px]">
        <ChatFeed scrollKey="conv-scroll" followTrigger={1}>
          <div>Mensagem 1</div>
        </ChatFeed>
      </div>
    );

    const feedEl = screen.getByTestId("chat-feed-scroll-container");
    Object.defineProperty(feedEl, "scrollHeight", { configurable: true, value: 1000 });
    Object.defineProperty(feedEl, "clientHeight", { configurable: true, value: 400 });
    feedEl.scrollTop = 100;

    fireEvent.scroll(feedEl);
    const jumpBtn = screen.getByTestId("chat-feed-scroll-to-bottom-btn");
    expect(jumpBtn).toHaveTextContent("Ir para o final");

    // Novo token de streaming chega enquanto usuário está lendo histórico acima: não rouba scroll
    rerender(
      <div className="flex flex-col h-[400px]">
        <ChatFeed scrollKey="conv-scroll" followTrigger={2}>
          <div>Mensagem 1</div>
          <div>Delta streaming</div>
        </ChatFeed>
      </div>
    );
    expect(feedEl.scrollTop).toBe(100);

    fireEvent.click(jumpBtn);
    expect(feedEl.scrollTop).toBe(1000);
    expect(screen.queryByTestId("chat-feed-scroll-to-bottom-btn")).toBeNull();
  });

  it("<ChatComposer /> aplica auto-grow, envia em Enter, quebra linha em Shift+Enter, preserva rascunhos por entityKey e suporta Parar", () => {
    const onSend = vi.fn();
    const onStop = vi.fn();

    const { rerender } = render(
      <ChatComposer
        entityKey="conv-A"
        placeholder="Digite aqui..."
        onSend={onSend}
      />
    );

    const textarea = screen.getByPlaceholderText("Digite aqui...") as HTMLTextAreaElement;
    Object.defineProperty(textarea, "scrollHeight", { configurable: true, value: 96 });
    applySeamlessAutoGrow(textarea);
    expect(textarea.style.height).toBe("96px");
    expect(textarea.style.overflowY).toBe("hidden");

    // Digitar rascunho em conv-A e trocar para conv-B
    fireEvent.change(textarea, { target: { value: "Rascunho A" } });
    rerender(
      <ChatComposer
        entityKey="conv-B"
        placeholder="Digite aqui..."
        onSend={onSend}
      />
    );
    expect((screen.getByPlaceholderText("Digite aqui...") as HTMLTextAreaElement).value).toBe("");

    // Voltar para conv-A restaura rascunho
    rerender(
      <ChatComposer
        entityKey="conv-A"
        placeholder="Digite aqui..."
        onSend={onSend}
      />
    );
    expect((screen.getByPlaceholderText("Digite aqui...") as HTMLTextAreaElement).value).toBe(
      "Rascunho A"
    );

    // Shift+Enter não envia
    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: true });
    expect(onSend).not.toHaveBeenCalled();

    // Enter envia
    fireEvent.keyDown(textarea, { key: "Enter", shiftKey: false });
    expect(onSend).toHaveBeenCalledWith("Rascunho A");

    // Estado isSending exibe botão Parar
    rerender(
      <ChatComposer
        entityKey="conv-A"
        placeholder="Digite aqui..."
        onSend={onSend}
        isSending
        onStop={onStop}
        stopTestId="composer-stop-btn"
      />
    );
    fireEvent.click(screen.getByTestId("composer-stop-btn"));
    expect(onStop).toHaveBeenCalledTimes(1);
  });
});
