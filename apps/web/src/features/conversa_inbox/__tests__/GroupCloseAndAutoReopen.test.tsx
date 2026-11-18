import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-grp-close-1",
  name: "Workspace Grupos Encerrar",
  slug: "ws-grp-close",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-18T00:00:00Z",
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
    pathname: "/crm/grupos",
    search: "",
    segments: ["crm", "grupos"],
    navigate: mockNavigate,
  }),
}));

describe("Tarefa #150 — Encerrar conversa em /crm/grupos, 2 abas paritárias e reabertura", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
  });

  it("exibe 2 abas (Ativos e Não lidos), encerra o grupo avançando para o próximo ativo e permite reabrir pelo filtro avançado", async () => {
    const user = userEvent.setup();

    let groupsState = [
      {
        id: "grp-1",
        workspace_id: mockWs.id,
        group_jid: "120363000111@g.us",
        instance_name: "M&M Representações",
        subject: "Grupo Obra Norte",
        description: "Equipe campo norte",
        participant_count: 14,
        is_monitored: true,
        unread_count: 2,
        last_message_at: "2026-11-18T12:00:00Z",
        last_message_preview: "Engenheiro:Foto enviada",
      },
      {
        id: "grp-2",
        workspace_id: mockWs.id,
        group_jid: "120363000222@g.us",
        instance_name: "M&M Representações",
        subject: "Grupo Obra Sul",
        description: "Equipe campo sul",
        participant_count: 9,
        is_monitored: true,
        unread_count: 0,
        last_message_at: "2026-11-18T11:30:00Z",
        last_message_preview: "Operador: Tudo certo",
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/whatsapp/instances")) {
        return {
          data: [
            {
              id: "inst-grp-1",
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
        return { data: groupsState };
      }
      if (url.includes("/conversa/groups/grp-1/messages")) {
        return {
          data: [
            {
              id: "m-g1",
              group_id: "grp-1",
              sender_jid: "5594999990001@s.whatsapp.net",
              sender_name: "Engenheiro",
              direction: "inbound",
              message_type: "text",
              body: "Bom dia no grupo Norte",
              created_at: "2026-11-18T12:00:00Z",
            },
          ],
        };
      }
      if (url.includes("/conversa/groups/grp-2/messages")) {
        return {
          data: [
            {
              id: "m-g2",
              group_id: "grp-2",
              sender_jid: "5594999990002@s.whatsapp.net",
              sender_name: "Operador",
              direction: "outbound",
              message_type: "text",
              body: "Tudo certo no grupo Sul",
              created_at: "2026-11-18T11:30:00Z",
            },
          ],
        };
      }
      return { data: [] };
    });

    const patchSpy = vi
      .spyOn(AXIOS_INSTANCE, "patch")
      .mockImplementation(async (url: string, body?: unknown) => {
        const payload = (body || {}) as {
          is_monitored?: boolean;
          mark_as_read?: boolean;
        };
        const targetId = url.split("/").pop() || "";
        groupsState = groupsState.map((g) =>
          g.id === targetId
            ? {
                ...g,
                is_monitored:
                  payload.is_monitored !== undefined
                    ? payload.is_monitored
                    : g.is_monitored,
                unread_count:
                  payload.mark_as_read || payload.is_monitored === false
                    ? 0
                    : g.unread_count,
              }
            : g
        );
        return { data: groupsState.find((g) => g.id === targetId) };
      });

    render(<ConversaGroupsView />);

    // Sub-sidebar exibe apenas as 2 abas paritárias com Inbox
    expect(await screen.findByRole("button", { name: "Ativos (2)" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Não lidos (1)" })).toBeTruthy();
    expect(screen.queryByText(/Arquiv\./i)).toBeNull();
    expect(screen.queryByText(/Todos \(/i)).toBeNull();

    // Grupo 1 selecionado no cabeçalho central com botão "Encerrar"
    expect(
      await screen.findByRole("button", {
        name: "Abrir Ficha do grupo Grupo Obra Norte",
      })
    ).toBeTruthy();
    const closeBtn = await screen.findByRole("button", { name: "Encerrar" });

    // Clicar em Encerrar envia PATCH { is_monitored: false, mark_as_read: true } e avança para Grupo 2
    await user.click(closeBtn);

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/groups/grp-1`,
        { is_monitored: false, mark_as_read: true }
      );
    });

    expect(
      await screen.findByRole("button", { name: "Ativos (1)" })
    ).toBeTruthy();
    expect(
      await screen.findByRole("button", {
        name: "Abrir Ficha do grupo Grupo Obra Sul",
      })
    ).toBeTruthy();

    // Abre Filtros avançados -> liga "Incluir grupos arquivados" -> abre Grupo 1 e clica em "Reabrir"
    await user.click(screen.getByRole("button", { name: "Filtros avançados" }));
    const includeSwitch = await screen.findByRole("switch", {
      name: "Incluir grupos arquivados",
    });
    await user.click(includeSwitch);

    expect(
      await screen.findByRole("button", { name: "Ativos (2)" })
    ).toBeTruthy();

    const grp1SidebarBtn = screen.getByRole("button", {
      name: /Grupo Obra Norte/i,
    });
    await user.click(grp1SidebarBtn);

    const reopenBtn = await screen.findByRole("button", { name: "Reabrir" });
    await user.click(reopenBtn);

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/groups/grp-1`,
        { is_monitored: true, mark_as_read: true }
      );
    });

    expect(await screen.findByRole("button", { name: "Encerrar" })).toBeTruthy();
  });
});
