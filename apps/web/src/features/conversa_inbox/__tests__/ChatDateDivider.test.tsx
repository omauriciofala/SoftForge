// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import {
  buildFirstMessageIdByDayMap,
  formatChatBubbleTimestamp,
  formatChatDateDividerLabel,
  getMessageLocalDayKey,
} from "@/features/conversa_inbox/components/ChatDateDivider";
import { AXIOS_INSTANCE } from "@/lib/api-client";

vi.mock("@/features/auth/AuthContext", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/features/auth/AuthContext")>();
  const authValue = {
    user: {
      id: "u-1",
      email: "mauricio@redepronta.com",
      full_name: "Maurício Operador",
      is_active: true,
      is_superuser: false,
      created_at: "2026-11-18T00:00:00Z",
    },
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn(),
    updateUser: vi.fn(),
  };
  return {
    ...actual,
    useAuth: () => authValue,
    useOptionalAuth: () => authValue,
  };
});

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

let scrollIntoViewMock: ReturnType<typeof vi.fn>;

describe("Tarefa #145 & #189 — Divisor diário estático e carimbo de data clicável nos balões", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    scrollIntoViewMock = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoViewMock as unknown as (
      arg?: boolean | ScrollIntoViewOptions
    ) => void;
  });

  afterEach(() => {
    cleanup();
  });

  it("mapeia corretamente a primeira mensagem de cada dia civil local via buildFirstMessageIdByDayMap", () => {
    const d1Early = new Date(2026, 10, 19, 8, 0, 0).toISOString();
    const d1Late = new Date(2026, 10, 19, 18, 30, 0).toISOString();
    const d2Early = new Date(2026, 10, 20, 9, 15, 0).toISOString();

    const map = buildFirstMessageIdByDayMap([
      { id: "msg-a", created_at: d1Early },
      { id: "msg-b", created_at: d1Late },
      { id: "msg-c", created_at: d2Early },
    ]);

    expect(map.get(getMessageLocalDayKey(d1Early))).toBe("msg-a");
    expect(map.get(getMessageLocalDayKey(d1Late))).toBe("msg-a");
    expect(map.get(getMessageLocalDayKey(d2Early))).toBe("msg-c");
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

    // Garante exibição do carimbo DD/MM/AA - HH:MM dentro dos balões mantendo o divisor diário estático
    expect(dividers[0].className).not.toContain("sticky");
    expect(dividers[1].className).not.toContain("sticky");
    expect(screen.getAllByText(formatChatBubbleTimestamp(toLocalIso(y1))).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(formatChatBubbleTimestamp(toLocalIso(y2))).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(formatChatBubbleTimestamp(toLocalIso(t1))).length).toBeGreaterThanOrEqual(1);

    // Tarefa #189: clicar no carimbo DD/MM/AA - HH:MM da 2ª mensagem de ontem leva à 1ª mensagem daquele dia
    const y2Bubble = msgY2.closest("#chat-msg-m-y2") as HTMLElement;
    const y2TimestampBtn = within(y2Bubble).getByTestId("chat-bubble-timestamp-btn");
    fireEvent.click(y2TimestampBtn);

    const firstYesterdayContainer = document.getElementById("chat-msg-m-y1");
    expect(firstYesterdayContainer?.className).toContain("ring-2");
    expect(y2Bubble.className).not.toContain("ring-2");

    await waitFor(
      () => {
        expect(scrollIntoViewMock).toHaveBeenCalledWith({
          behavior: "smooth",
          block: "center",
        });
      },
      { timeout: 2000 }
    );
  });

  it("em /crm/grupos, clicar no carimbo DD/MM/AA - HH:MM do balão expande o histórico se necessário e salta para a 1ª mensagem do dia", async () => {
    const baseDay = new Date(2026, 10, 20, 8, 0, 0);
    // 85 mensagens no mesmo dia (> MESSAGE_WINDOW_STEP = 80), deixando gmsg-0 inicialmente oculta
    const groupMessages = Array.from({ length: 85 }, (_, idx) => {
      const msgDate = new Date(baseDay.getTime() + idx * 60_000).toISOString();
      return {
        id: `gmsg-${idx}`,
        group_id: "grp-jump-1",
        sender_jid: "5594999990001@s.whatsapp.net",
        sender_name: idx % 2 === 0 ? "Engenheiro" : "Operador",
        direction: idx % 2 === 0 ? ("inbound" as const) : ("outbound" as const),
        message_type: "text",
        body: `Mensagem do dia #${idx}`,
        created_at: msgDate,
      };
    });

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/whatsapp/instances")) {
        return {
          data: [
            {
              id: "inst-1",
              name: "M&M Representações",
              status: "connected",
              is_active: true,
              settings: {
                read_receipt_mode: "on_reply_or_close",
                view_read_delay_seconds: 3,
              },
            },
          ],
        };
      }
      if (url.includes("/conversa/groups") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "grp-jump-1",
              workspace_id: mockWs.id,
              group_jid: "120363000999@g.us",
              instance_name: "M&M Representações",
              subject: "Grupo Obra Timeline",
              description: "Grupo teste",
              participant_count: 8,
              is_monitored: true,
              unread_count: 0,
              last_message_at: groupMessages[groupMessages.length - 1].created_at,
              last_message_preview: "Mensagem do dia #84",
            },
          ],
        };
      }
      if (url.includes("/conversa/groups/grp-jump-1/messages")) {
        return { data: groupMessages };
      }
      return { data: [] };
    });

    render(<ConversaGroupsView />);

    expect(await screen.findByText("Mensagem do dia #84")).toBeTruthy();
    expect(document.getElementById("chat-msg-gmsg-0")).toBeNull();

    const lastBubble = document.getElementById("chat-msg-gmsg-84") as HTMLElement;
    expect(lastBubble).toBeTruthy();
    const timestampBtn = within(lastBubble).getByTestId("chat-bubble-timestamp-btn");
    fireEvent.click(timestampBtn);

    await waitFor(
      () => {
        const firstOfDay = document.getElementById("chat-msg-gmsg-0");
        expect(firstOfDay).toBeTruthy();
        expect(firstOfDay?.className).toContain("ring-2");
        expect(scrollIntoViewMock).toHaveBeenCalledWith({
          behavior: "smooth",
          block: "center",
        });
      },
      { timeout: 3000 }
    );
  });
});
