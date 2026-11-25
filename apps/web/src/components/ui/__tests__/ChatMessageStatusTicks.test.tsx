import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ChatMessageInfoModal } from "@/components/ui/chat-message-info-modal";
import {
  buildMessageReceiptTooltip,
  ChatMessageStatusTicks,
  computeGroupReceiptSummary,
  resolveAggregateAlbumStatus,
} from "@/components/ui/chat-message-status-ticks";

describe("ChatMessageStatusTicks e ChatMessageInfoModal (DKU-U2E)", () => {
  afterEach(() => {
    cleanup();
  });

  it("renderiza os 6 estados visuais padrão WhatsApp Web com cor azul viva em read/played", () => {
    const { rerender } = render(<ChatMessageStatusTicks status="pending" />);
    expect(screen.getByTestId("chat-message-status-ticks")).toHaveAttribute(
      "data-status",
      "pending"
    );
    expect(screen.getByTestId("chat-message-status-ticks")).toHaveAttribute(
      "title",
      "Enviando..."
    );

    rerender(<ChatMessageStatusTicks status="sent" />);
    expect(screen.getByTestId("chat-message-status-ticks")).toHaveAttribute(
      "data-status",
      "sent"
    );

    rerender(<ChatMessageStatusTicks status="delivered" />);
    expect(screen.getByTestId("chat-message-status-ticks")).toHaveAttribute(
      "data-status",
      "delivered"
    );

    rerender(<ChatMessageStatusTicks status="read" />);
    const readTick = screen.getByTestId("chat-message-status-ticks");
    expect(readTick).toHaveAttribute("data-status", "read");
    expect(readTick.className).toContain("text-sky-500");

    rerender(<ChatMessageStatusTicks status="played" isAudio />);
    const playedTick = screen.getByTestId("chat-message-status-ticks");
    expect(playedTick).toHaveAttribute("data-status", "played");
    expect(playedTick.className).toContain("text-sky-500");

    rerender(
      <ChatMessageStatusTicks status="failed" errorMessage="Instância desconectada" />
    );
    const failedTick = screen.getByTestId("chat-message-status-ticks");
    expect(failedTick).toHaveAttribute("data-status", "failed");
    expect(failedTick.className).toContain("text-destructive");
    expect(failedTick).toHaveAttribute("title", "Instância desconectada");
  });

  it("computa menor estágio em álbuns, resumo em grupos e tooltips detalhados", () => {
    expect(resolveAggregateAlbumStatus(["read", "delivered", "played"])).toBe("delivered");
    expect(resolveAggregateAlbumStatus(["read", "played"])).toBe("read");
    expect(resolveAggregateAlbumStatus(["read", "failed"])).toBe("failed");

    const summary = computeGroupReceiptSummary(
      {
        "551191@s.whatsapp.net": {
          delivered_at: "2026-11-24T12:00:00Z",
          read_at: "2026-11-24T12:01:00Z",
        },
        "551192@s.whatsapp.net": {
          delivered_at: "2026-11-24T12:00:00Z",
          read_at: "2026-11-24T12:02:00Z",
        },
        "551193@s.whatsapp.net": {
          delivered_at: "2026-11-24T12:00:00Z",
          read_at: "2026-11-24T12:03:00Z",
        },
        "551194@s.whatsapp.net": {
          delivered_at: "2026-11-24T12:00:00Z",
        },
        "551195@s.whatsapp.net": {
          delivered_at: "2026-11-24T12:00:00Z",
        },
      },
      6
    );
    expect(summary).toEqual({
      expectedCount: 5,
      deliveredCount: 5,
      readCount: 3,
      playedCount: 0,
      pendingCount: 0,
    });
    expect(
      buildMessageReceiptTooltip({
        status: "delivered",
        groupReceiptSummary: summary,
      })
    ).toBe("Lido por 3 de 5 · Entregue para 5 de 5");

    const directTooltip = buildMessageReceiptTooltip({
      status: "played",
      isAudio: true,
      deliveredAt: "2026-11-24T14:00:00Z",
      readAt: "2026-11-24T14:01:00Z",
      playedAt: "2026-11-24T14:02:00Z",
    });
    expect(directTooltip).toContain("Ouvida");
    expect(directTooltip).toContain("Lida");
    expect(directTooltip).toContain("Entregue");
  });

  it("dispara onClick quando interativo e renderiza ChatMessageInfoModal em modo 1:1 e grupo", () => {
    const onTickClick = vi.fn();
    render(<ChatMessageStatusTicks status="read" onClick={onTickClick} />);
    fireEvent.click(screen.getByTestId("chat-message-status-ticks"));
    expect(onTickClick).toHaveBeenCalledTimes(1);

    const { rerender } = render(
      <ChatMessageInfoModal
        open
        onClose={() => {}}
        mode="direct"
        previewText="Áudio explicando o orçamento"
        sentAt="2026-11-24T14:00:00Z"
        status="played"
        deliveredAt="2026-11-24T14:01:00Z"
        readAt="2026-11-24T14:02:00Z"
        playedAt="2026-11-24T14:03:00Z"
        isAudio
      />
    );
    const modal1to1 = screen.getByTestId("chat-message-info-modal");
    expect(within(modal1to1).getByTestId("msg-info-played-row")).toBeInTheDocument();
    expect(within(modal1to1).getByTestId("msg-info-read-row")).toBeInTheDocument();
    expect(within(modal1to1).getByTestId("msg-info-delivered-row")).toBeInTheDocument();

    rerender(
      <ChatMessageInfoModal
        open
        onClose={() => {}}
        mode="group"
        previewText="Aviso para a equipe de campo"
        sentAt="2026-11-24T15:00:00Z"
        status="delivered"
        groupParticipantCount={5}
        groupReceipts={{
          "551191@s.whatsapp.net": {
            jid: "551191@s.whatsapp.net",
            phone: "551191",
            name: "Ana Campo",
            delivered_at: "2026-11-24T15:01:00Z",
            read_at: "2026-11-24T15:02:00Z",
          },
          "551192@s.whatsapp.net": {
            jid: "551192@s.whatsapp.net",
            phone: "551192",
            name: "Carlos Obra",
            delivered_at: "2026-11-24T15:01:00Z",
          },
        }}
      />
    );
    const modalGroup = screen.getByTestId("chat-message-info-modal");
    expect(within(modalGroup).getByTestId("msg-info-read-section")).toHaveTextContent("Lida por (1)");
    expect(within(modalGroup).getByTestId("msg-info-read-section")).toHaveTextContent("Ana Campo");
    expect(within(modalGroup).getByTestId("msg-info-delivered-section")).toHaveTextContent("Entregue para (1)");
    expect(within(modalGroup).getByTestId("msg-info-delivered-section")).toHaveTextContent("Carlos Obra");
    expect(within(modalGroup).getByTestId("msg-info-pending-section")).toHaveTextContent("2 participante(s) pendente(s)");
  });
});
