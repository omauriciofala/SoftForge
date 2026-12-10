import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ChatBubbleTimestamp } from "@/components/ui/chat-feed";
import { ChatMessageInfoModal } from "@/components/ui/chat-message-info-modal";
import { ConversaThreadAuditModal } from "@/features/conversa_conversas/ConversaThreadAuditModal";
import {
  ChatBubbleHoverMenu,
  formatMessageCode,
  resolveCopyableMessageText,
  useChatBubbleCopyFeedback,
} from "@/features/conversa_inbox/components/chatReplyAndMentionUtils";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-msg-copy-1",
  name: "Workspace Mensagens",
  slug: "ws-msg-copy",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-12-10T10:00:00Z",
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
    pathname: "/crm/conversas/CNV-1001",
    search: "",
    segments: ["crm", "conversas", "CNV-1001"],
    navigate: vi.fn(),
  }),
}));

function BubbleHarness({
  id,
  code,
  messageType = "text",
  body = "Olá, segue proposta!",
  caption,
  transcriptionStatus,
  transcriptionText,
}: {
  id: string;
  code?: string | null;
  messageType?: string;
  body?: string;
  caption?: string | null;
  transcriptionStatus?: string | null;
  transcriptionText?: string | null;
}) {
  const { copyMessageText, copyMessageId, getFeedbackLabel } = useChatBubbleCopyFeedback();
  const msgCode = formatMessageCode({ id, code });
  const copyText = resolveCopyableMessageText({
    messageType,
    body,
    caption,
    transcriptionStatus,
    transcriptionText,
  });

  return (
    <div className="group/bubble relative">
      <ChatBubbleHoverMenu
        onReply={vi.fn()}
        onCopyMessage={copyText ? () => copyMessageText(id, copyText) : undefined}
        onCopyMessageId={msgCode ? () => copyMessageId(id, msgCode) : undefined}
        isOutbound
      />
      <ChatBubbleTimestamp
        isoDate="2026-12-10T14:30:00Z"
        direction="outbound"
        status="read"
        messageCode={msgCode || null}
        onCopyMessageCode={msgCode ? () => copyMessageId(id, msgCode) : undefined}
        copiedFeedbackLabel={getFeedbackLabel(id)}
      />
    </div>
  );
}

describe("27F-REM — Copiar mensagem/ID no menu da seta e carimbo MSG-XXXXXX", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    Element.prototype.scrollIntoView = vi.fn();
  });

  function spyClipboard() {
    if (!navigator.clipboard) {
      Object.defineProperty(navigator, "clipboard", {
        value: { writeText: vi.fn().mockResolvedValue(undefined) },
        configurable: true,
      });
    }
    return vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
  }

  afterEach(() => {
    cleanup();
  });

  it("resolveCopyableMessageText e formatMessageCode respeitam regras por tipo de mensagem", () => {
    expect(
      formatMessageCode({ id: "7f3a9c11-2222-3333-4444-555566667777", code: null })
    ).toBe("MSG-7F3A9C");
    expect(
      formatMessageCode({ id: "opt-1234", code: null, status: "pending" })
    ).toBe("");
    expect(
      resolveCopyableMessageText({ messageType: "text", body: "  Texto puro  " })
    ).toBe("Texto puro");
    expect(
      resolveCopyableMessageText({
        messageType: "image",
        body: "[image]",
        caption: "Foto da fachada",
      })
    ).toBe("Foto da fachada");
    expect(
      resolveCopyableMessageText({ messageType: "image", body: "[image]" })
    ).toBeNull();
    expect(
      resolveCopyableMessageText({ messageType: "sticker", body: "[sticker]" })
    ).toBeNull();
    expect(
      resolveCopyableMessageText({
        messageType: "audio",
        body: "[audio]",
        transcriptionStatus: "completed",
        transcriptionText: "Transcrição do cliente",
      })
    ).toBe("Transcrição do cliente");
    expect(
      resolveCopyableMessageText({
        messageType: "audio",
        body: "[audio]",
        transcriptionStatus: "none",
      })
    ).toBeNull();
  });

  it("copia texto puro, copia ID pelo menu da seta e copia ID clicando no carimbo do rodapé", async () => {
    const user = userEvent.setup();
    const writeTextMock = spyClipboard();
    render(
      <BubbleHarness
        id="msg-uuid-1"
        code="MSG-A1B2C3"
        body="Bom dia! Segue o orçamento."
      />
    );

    const idStamp = screen.getByTestId("chat-bubble-id-stamp");
    expect(idStamp.textContent).toContain("MSG-A1B2C3");

    // 1. Clique direto no carimbo copia o ID
    await user.click(idStamp);
    expect(writeTextMock).toHaveBeenCalledWith("MSG-A1B2C3");
    expect(screen.getByTestId("chat-bubble-copy-feedback").textContent).toContain("ID copiado");

    // 2. Menu da seta -> Copiar mensagem
    await user.click(screen.getByTestId("chat-bubble-menu-btn"));
    await user.click(screen.getByTestId("chat-bubble-copy-action"));
    expect(writeTextMock).toHaveBeenCalledWith("Bom dia! Segue o orçamento.");
    expect(screen.getByTestId("chat-bubble-copy-feedback").textContent).toContain("Copiada");

    // 3. Menu da seta -> Copiar ID
    await user.click(screen.getByTestId("chat-bubble-menu-btn"));
    await user.click(screen.getByTestId("chat-bubble-copy-id-action"));
    expect(writeTextMock).toHaveBeenLastCalledWith("MSG-A1B2C3");
    expect(screen.getByTestId("chat-bubble-copy-feedback").textContent).toContain("ID copiado");
  });

  it("oculta 'Copiar mensagem' em figurinha e áudio sem transcrição, mantendo 'Copiar ID'", async () => {
    const user = userEvent.setup();
    const writeTextMock = spyClipboard();
    const { rerender } = render(
      <BubbleHarness
        id="msg-stk-1"
        code="MSG-STK111"
        messageType="sticker"
        body="[sticker]"
      />
    );

    await user.click(screen.getByTestId("chat-bubble-menu-btn"));
    expect(screen.queryByTestId("chat-bubble-copy-action")).toBeNull();
    expect(screen.getByTestId("chat-bubble-copy-id-action")).toBeTruthy();
    await user.keyboard("{Escape}");

    rerender(
      <BubbleHarness
        id="msg-aud-1"
        code="MSG-AUD222"
        messageType="audio"
        body="[audio]"
        transcriptionStatus="completed"
        transcriptionText="Áudio transcrito com sucesso"
      />
    );

    await user.click(screen.getByTestId("chat-bubble-menu-btn"));
    await user.click(screen.getByTestId("chat-bubble-copy-action"));
    expect(writeTextMock).toHaveBeenCalledWith("Áudio transcrito com sucesso");
  });

  it("exibe e copia MSG-XXXXXX no modal Dados da mensagem", async () => {
    const user = userEvent.setup();
    const writeTextMock = spyClipboard();
    render(
      <ChatMessageInfoModal
        open
        onClose={vi.fn()}
        mode="direct"
        previewText="Mensagem auditável"
        sentAt="2026-12-10T14:30:00Z"
        messageCode="MSG-INFO99"
        status="read"
      />
    );

    const copyBtn = screen.getByTestId("msg-info-copy-id-btn");
    expect(copyBtn.textContent).toContain("MSG-INFO99");
    await user.click(copyBtn);
    expect(writeTextMock).toHaveBeenCalledWith("MSG-INFO99");
    expect(copyBtn.textContent).toContain("ID copiado");
  });

  it("filtra por código MSG-XXXXXX e copia mensagem na Auditoria de Conversas", async () => {
    const user = userEvent.setup();
    const writeTextMock = spyClipboard();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads/by-ref/CNV-1001")) {
        return {
          data: {
            id: "th-audit-1",
            code: "CNV-1001",
            workspace_id: mockWs.id,
            contact_id: "ct-1",
            contact_name: "Ana Paula",
            contact_wa_identity: "5511988887777@s.whatsapp.net",
            channel: "whatsapp",
            status: "open",
            ai_paused: false,
            unread_count: 0,
            window_open: true,
            is_test: false,
            started_at: "2026-12-10T12:00:00Z",
            messages_count: 2,
          },
        };
      }
      if (url.includes("/conversa/threads/th-audit-1/messages")) {
        return {
          data: [
            {
              id: "m-1",
              code: "MSG-111AAA",
              thread_id: "th-audit-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Ana Paula",
              message_type: "text",
              body: "Primeira dúvida sobre contrato",
              status: "delivered",
              created_at: "2026-12-10T12:05:00Z",
            },
            {
              id: "m-2",
              code: "MSG-222BBB",
              thread_id: "th-audit-1",
              direction: "outbound",
              sender_type: "operator",
              sender_name: "Operador",
              message_type: "text",
              body: "Segunda resposta detalhada",
              status: "read",
              created_at: "2026-12-10T12:06:00Z",
            },
          ],
        };
      }
      return { data: [] };
    });

    render(
      <ConversaThreadAuditModal
        open
        threadRef="CNV-1001"
        onClose={vi.fn()}
      />
    );

    await screen.findByText("Primeira dúvida sobre contrato");
    expect(screen.getByText("MSG-111AAA")).toBeTruthy();
    expect(screen.getByText("MSG-222BBB")).toBeTruthy();

    const searchInput = screen.getByPlaceholderText(/Buscar mensagem/i);
    await user.type(searchInput, "MSG-222BBB");

    await waitFor(() => {
      expect(screen.queryByText("Primeira dúvida sobre contrato")).toBeNull();
      expect(screen.getByText("Segunda resposta detalhada")).toBeTruthy();
    });

    await user.click(screen.getByTestId("chat-bubble-menu-btn"));
    await user.click(screen.getByTestId("chat-bubble-copy-action"));
    expect(writeTextMock).toHaveBeenCalledWith("Segunda resposta detalhada");
  });
});
