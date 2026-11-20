import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import {
  formatChatBubbleTimestamp,
  formatChatDateDividerLabel,
  getMessageLocalDayKey,
} from "@/features/conversa_inbox/components/ChatDateDivider";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-divider-1",
  name: "Workspace Divider",
  slug: "ws-divider",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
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

function toLocalIso(d: Date): string {
  return d.toISOString();
}

describe("Tarefa #145 — Linha separadora discreta de data por dia nas timelines do Conversa", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
  });

  it("formata corretamente Hoje, Ontem e Dia da Semana · DD/MM/AAAA usando calendário civil local", () => {
    const refNow = new Date(2026, 10, 18, 15, 30, 0); // 18/11/2026 (Quarta)
    const todayEarly = new Date(2026, 10, 18, 0, 5, 0);
    const yesterdayLate = new Date(2026, 10, 17, 23, 55, 0);
    const twoDaysAgo = new Date(2026, 10, 16, 14, 10, 0); // 16/11/2026 (Segunda)

    expect(formatChatDateDividerLabel(toLocalIso(todayEarly), refNow)).toBe(
      "Hoje · 18/11/2026"
    );
    expect(formatChatDateDividerLabel(toLocalIso(yesterdayLate), refNow)).toBe(
      "Ontem · 17/11/2026"
    );
    expect(formatChatDateDividerLabel(toLocalIso(twoDaysAgo), refNow)).toBe(
      "Seg · 16/11/2026"
    );

    expect(getMessageLocalDayKey(toLocalIso(yesterdayLate))).toBe("2026-11-17");
    expect(getMessageLocalDayKey(toLocalIso(todayEarly))).toBe("2026-11-18");
    expect(getMessageLocalDayKey("")).toBe("");
    expect(formatChatDateDividerLabel("invalid-date", refNow)).toBe("");

    expect(
      formatChatBubbleTimestamp(toLocalIso(new Date(2026, 10, 20, 16, 5, 0)))
    ).toBe("20/11/26 - 16:05");
    expect(formatChatBubbleTimestamp("invalid-date")).toBe("");
    expect(formatChatBubbleTimestamp(null)).toBe("");
  });

  it("renderiza em /crm/inbox exatamente 1 divisor por dia (Ontem antes das 2 mensagens de ontem e Hoje antes da mensagem de hoje)", async () => {
    const now = new Date();
    const y1 = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1, 9, 15, 0);
    const y2 = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1, 17, 40, 0);
    const t1 = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 8, 5, 0);

    const expectedYesterday = formatChatDateDividerLabel(toLocalIso(y1), now);
    const expectedToday = formatChatDateDividerLabel(toLocalIso(t1), now);

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-days-1",
              code: "CNV-DAY1",
              workspace_id: mockWs.id,
              contact_id: "ct-days-1",
              contact_name: "Cliente Diário",
              contact_wa_identity: "5599977771111@s.whatsapp.net",
              contact_phone: "5599977771111",
              channel: "whatsapp",
              status: "open",
              unread_count: 1,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: toLocalIso(y1),
              closed_at: null,
            },
          ],
        };
      }
      if (url.includes("/conversa/threads/th-days-1/messages")) {
        return {
          data: [
            {
              id: "m-y1",
              thread_id: "th-days-1",
              direction: "inbound",
              sender_type: "contact",
              message_type: "text",
              body: "Primeira mensagem de ontem",
              status: "delivered",
              created_at: toLocalIso(y1),
            },
            {
              id: "m-y2",
              thread_id: "th-days-1",
              direction: "outbound",
              sender_type: "operator",
              message_type: "text",
              body: "Resposta no mesmo dia de ontem",
              status: "sent",
              created_at: toLocalIso(y2),
            },
            {
              id: "m-t1",
              thread_id: "th-days-1",
              direction: "inbound",
              sender_type: "contact",
              message_type: "text",
              body: "Bom dia, mensagem de hoje",
              status: "delivered",
              created_at: toLocalIso(t1),
            },
          ],
        };
      }
      if (url.includes("/conversa/contacts/ct-days-1")) {
        return {
          data: {
            id: "ct-days-1",
            name: "Cliente Diário",
            name_source: "manual",
            phone: "5599977771111",
            wa_identity: "5599977771111@s.whatsapp.net",
            channel: "whatsapp",
            ficha: {},
          },
        };
      }
      return { data: [] };
    });

    render(<ConversaInboxView />);

    expect(await screen.findByText("Bom dia, mensagem de hoje")).toBeTruthy();

    const dividers = screen.getAllByTestId("chat-date-divider");
    expect(dividers).toHaveLength(2);
    expect(within(dividers[0]).getByText(expectedYesterday)).toBeTruthy();
    expect(within(dividers[1]).getByText(expectedToday)).toBeTruthy();

    // Garante a ordem DOM: divisor Ontem -> msg y1 -> msg y2 -> divisor Hoje -> msg t1
    const msgY2 = screen.getByText("Resposta no mesmo dia de ontem");
    const msgT1 = screen.getByText("Bom dia, mensagem de hoje");
    expect(
      dividers[0].compareDocumentPosition(msgY2) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
    expect(
      msgY2.compareDocumentPosition(dividers[1]) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
    expect(
      dividers[1].compareDocumentPosition(msgT1) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();

    // Garante exibição do carimbo DD/MM/AA - HH:MM dentro dos balões mantendo o divisor diário
    expect(screen.getAllByText(formatChatBubbleTimestamp(toLocalIso(y1))).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(formatChatBubbleTimestamp(toLocalIso(y2))).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(formatChatBubbleTimestamp(toLocalIso(t1))).length).toBeGreaterThanOrEqual(1);
  });
});
