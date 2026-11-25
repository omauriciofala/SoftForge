import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

vi.mock("@/features/auth/AuthContext", async (importOriginal) => {
  const mod = (await importOriginal()) as Record<string, unknown>;
  return {
    ...mod,
    useOptionalAuth: () => ({
      user: {
        id: "u-fwd-1",
        email: "mauricio@redepronta.com",
        full_name: "Maurício Operador",
        is_active: true,
        is_superuser: false,
        created_at: "2026-11-19T00:00:00Z",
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
  id: "ws-fwd-1",
  name: "Workspace Encaminhar",
  slug: "ws-fwd",
  owner_id: "u-fwd-1",
  role: "owner" as const,
  created_at: "2026-11-19T00:00:00Z",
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

describe("Encaminhar mídia, documento e mensagem em /crm/inbox", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    Element.prototype.scrollIntoView = vi.fn();
  });

  it("abre modal Encaminhar pelo botão do documento, permite limpar legenda e dispara para conversa e grupo", async () => {
    const user = userEvent.setup();
    const docMsgId = "msg-doc-100";
    const sfId = "99999999-1111-2222-3333-444444444444";

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads?status=open")) {
        return {
          data: [
            {
              id: "thr-1",
              workspace_id: mockWs.id,
              contact_id: "cnt-1",
              contact_name: "Carlos Cliente",
              contact_wa_identity: "5511999991111",
              contact_phone: "5511999991111",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              last_message_preview: "contrato.pdf",
              last_message_at: "2026-11-19T12:00:00Z",
            },
            {
              id: "thr-2",
              workspace_id: mockWs.id,
              contact_id: "cnt-2",
              contact_name: "Maria Destino",
              contact_wa_identity: "5511999992222",
              contact_phone: "5511999992222",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              last_message_preview: "Oi",
              last_message_at: "2026-11-19T11:00:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/threads/thr-1/messages")) {
        return {
          data: [
            {
              id: docMsgId,
              thread_id: "thr-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Carlos Cliente",
              message_type: "document",
              body: "Segue contrato assinado",
              media_url: `/api/v1/storage/files/${sfId}/download`,
              media_filename: "contrato.pdf",
              media_mime_type: "application/pdf",
              stored_file_id: sfId,
              stored_file_code: "ARQ-0010",
              status: "read",
              created_at: "2026-11-19T12:00:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/groups")) {
        return {
          data: [
            {
              id: "grp-1",
              group_jid: "1203630111@g.us",
              instance_name: "principal",
              subject: "Diretoria",
              participant_count: 4,
              is_monitored: true,
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/contacts/cnt-1")) {
        return {
          data: {
            id: "cnt-1",
            name: "Carlos Cliente",
            wa_identity: "5511999991111",
            phone: "5511999991111",
            channel: "whatsapp",
            ficha: {},
          },
        } as never;
      }
      if (url.includes("/conversa/contacts") || url.includes("/pessoas/list") || url.includes("/conversa/templates")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        total_targets: 2,
        succeeded_count: 2,
        failed_count: 0,
        results: [
          { kind: "thread", target_id: "thr-2", success: true, sent_count: 1 },
          { kind: "group", target_id: "grp-1", success: true, sent_count: 1 },
        ],
      },
    } as never);

    render(<ConversaInboxView />);

    await waitFor(() => {
      expect(screen.getAllByTestId("chat-bubble-menu-btn").length).toBeGreaterThanOrEqual(1);
    });

    expect(screen.queryByTestId(`doc-forward-btn-${docMsgId}`)).toBeNull();
    const bubbleMenus = screen.getAllByTestId("chat-bubble-menu-btn");
    await user.click(bubbleMenus[bubbleMenus.length - 1]);
    await user.click(screen.getByTestId("chat-bubble-forward-action"));

    await waitFor(() => {
      expect(screen.getByLabelText("Legenda")).toHaveValue("Segue contrato assinado");
    });

    const captionInput = screen.getByLabelText("Legenda");
    await user.clear(captionInput);
    await user.type(captionInput, "Contrato revisado");

    await waitFor(() => {
      expect(screen.getByTestId("forward-target-thread-thr-2")).toBeInTheDocument();
    });

    await user.click(screen.getByTestId("forward-target-thread-thr-2"));
    await user.click(screen.getByTestId("forward-target-group-grp-1"));

    await user.click(screen.getByTestId("forward-submit-btn"));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/messages/forward`,
        expect.objectContaining({
          caption_override: "Contrato revisado",
          items: [
            expect.objectContaining({
              message_type: "document",
              stored_file_id: sfId,
              media_filename: "contrato.pdf",
            }),
          ],
          targets: expect.arrayContaining([
            expect.objectContaining({ kind: "thread", target_id: "thr-2" }),
            expect.objectContaining({ kind: "group", target_id: "grp-1" }),
          ]),
        })
      );
    });

    expect(getSpy).toHaveBeenCalled();
  });
});
