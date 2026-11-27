import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaThreadAuditModal } from "@/features/conversa_conversas/ConversaThreadAuditModal";
import { ConversaThreadAuditView } from "@/features/conversa_conversas/ConversaThreadAuditView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-audit-modal-1",
  name: "Workspace Audit Modal",
  slug: "ws-audit-modal",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
};

const mockNavigate = vi.fn();
let mockSegments: string[] = ["crm", "conversas", "CNV-MOD1"];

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
    pathname: `/${mockSegments.join("/")}`,
    search: "",
    segments: mockSegments,
    navigate: mockNavigate,
  }),
}));

function mockAuditRequests(status: "open" | "closed" = "open") {
  vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
    if (url.includes("/conversa/threads/by-ref/")) {
      return {
        data: {
          id: "th-mod-1",
          code: "CNV-MOD1",
          workspace_id: mockWs.id,
          contact_id: "ct-mod-1",
          contact_name: "Ana Auditoria",
          contact_slug: "ana-auditoria",
          contact_person_id: "person-mod-1",
          contact_person_name: "Ana Pessoa Ltda",
          contact_person_code: 42,
          contact_wa_identity: "5599911112222@s.whatsapp.net",
          contact_phone: "5599911112222",
          channel: "whatsapp",
          status,
          unread_count: 0,
          is_test: false,
          ai_paused: false,
          window_open: status === "open",
          started_at: "2026-11-26T08:00:00Z",
          closed_at: status === "closed" ? "2026-11-26T09:00:00Z" : null,
          messages_count: 1,
        },
      };
    }
    if (url.includes("/conversa/threads/th-mod-1/messages")) {
      return {
        data: [
          {
            id: "msg-mod-1",
            thread_id: "th-mod-1",
            direction: "inbound",
            sender_type: "contact",
            sender_name: "Ana Auditoria",
            message_type: "text",
            body: "Olá, conferindo auditoria em modal.",
            status: "delivered",
            created_at: "2026-11-26T08:05:00Z",
          },
        ],
      };
    }
    if (url.includes("/conversa/agent/config")) {
      return { data: { is_enabled: true } };
    }
    return { data: [] };
  });
}

describe("2U7-PMW — ConversaThreadAuditModal (Tela Cheia, sourceContext e Esc)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    mockSegments = ["crm", "conversas", "CNV-MOD1"];
  });

  afterEach(() => {
    cleanup();
  });

  it("respeita sourceContext (standalone, inbox, contact_history) e trava modo tela cheia sem botão Restaurar janela", async () => {
    mockAuditRequests("open");
    const onClose = vi.fn();

    const { rerender } = render(
      <ConversaThreadAuditModal
        open
        threadRef="CNV-MOD1"
        sourceContext="standalone"
        onClose={onClose}
      />
    );

    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByTestId("audit-thread-code")).toHaveTextContent("CNV-MOD1");
    expect(within(dialog).queryByRole("button", { name: /Restaurar janela/i })).toBeNull();
    expect(within(dialog).getByRole("button", { name: "Histórico do Contato" })).toBeInTheDocument();
    expect(
      within(dialog).getByRole("button", { name: "Abrir na Caixa de Entrada" })
    ).toBeInTheDocument();

    rerender(
      <ConversaThreadAuditModal
        open
        threadRef="CNV-MOD1"
        sourceContext="inbox"
        onClose={onClose}
      />
    );
    await within(screen.getByRole("dialog")).findByTestId("audit-thread-code");
    expect(
      within(screen.getByRole("dialog")).getByRole("button", { name: "Histórico do Contato" })
    ).toBeInTheDocument();
    expect(
      within(screen.getByRole("dialog")).queryByRole("button", {
        name: "Abrir na Caixa de Entrada",
      })
    ).toBeNull();

    rerender(
      <ConversaThreadAuditModal
        open
        threadRef="CNV-MOD1"
        sourceContext="contact_history"
        onClose={onClose}
      />
    );
    await within(screen.getByRole("dialog")).findByTestId("audit-thread-code");
    expect(
      within(screen.getByRole("dialog")).queryByRole("button", { name: "Histórico do Contato" })
    ).toBeNull();
    expect(
      within(screen.getByRole("dialog")).getByRole("button", {
        name: "Abrir na Caixa de Entrada",
      })
    ).toBeInTheDocument();
  });

  it("não fecha o modal pai com Esc enquanto a Galeria interna estiver aberta, e fecha ao pressionar Esc com tudo livre", async () => {
    mockAuditRequests("open");
    const onClose = vi.fn();

    render(
      <ConversaThreadAuditModal
        open
        threadRef="CNV-MOD1"
        sourceContext="inbox"
        onClose={onClose}
      />
    );

    await screen.findByTestId("audit-thread-code");

    // Abre a Galeria interna clicando em "0 item(ns)"
    fireEvent.click(screen.getByRole("button", { name: /0 item\(ns\)/i }));
    expect(screen.getByText("Galeria da conversa")).toBeInTheDocument();

    // Primeiro Esc fecha apenas a Galeria interna e NÃO dispara onClose do modal pai
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.queryByText("Galeria da conversa")).not.toBeInTheDocument();

    // Segundo Esc (agora sem sub-modal ativo) fecha o modal pai
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("em acesso direto /crm/conversas/CNV-MOD1 navega para /crm/inbox?thread=CNV-MOD1 se aberta e /crm/inbox se encerrada", async () => {
    mockAuditRequests("open");
    const { unmount } = render(<ConversaThreadAuditView />);

    await screen.findByTestId("audit-thread-code");
    fireEvent.click(screen.getByRole("button", { name: "Fechar" }));

    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith("/crm/inbox?thread=CNV-MOD1");
    });

    unmount();
    mockNavigate.mockReset();
    vi.restoreAllMocks();
    mockAuditRequests("closed");

    render(<ConversaThreadAuditView />);
    await screen.findByTestId("audit-thread-code");
    fireEvent.click(screen.getByRole("button", { name: "Fechar" }));

    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith("/crm/inbox");
    });
  });
});
