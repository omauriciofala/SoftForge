import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

vi.mock("@/features/auth/AuthContext", async (importOriginal) => {
  const mod = (await importOriginal()) as Record<string, unknown>;
  return {
    ...mod,
    useOptionalAuth: () => ({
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
    }),
  };
});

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

    // Grupo 1 selecionado no cabeçalho central com botão "Encerrar", sem botão Galeria no cabeçalho, e com botão Galeria apenas no Drawer da Ficha
    const openGroupFichaBtn = await screen.findByRole("button", {
      name: "Abrir Ficha do grupo Grupo Obra Norte",
    });
    expect(screen.queryByTestId("group-header-gallery-btn")).toBeNull();
    await user.click(openGroupFichaBtn);
    expect(await screen.findByTestId("group-ficha-gallery-btn")).toBeTruthy();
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

  it("usa o mesmo ChatConversationComposer do Inbox em /crm/grupos sem Autor/Equipe, com PTT, Enter e palco Ctrl+V (#151)", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "grp-1",
              workspace_id: mockWs.id,
              group_jid: "120363000111@g.us",
              instance_name: "M&M Representações",
              subject: "Grupo Obra Norte",
              participant_count: 14,
              is_monitored: true,
              unread_count: 0,
              last_message_at: "2026-11-18T12:00:00Z",
              last_message_preview: "Engenheiro: Olá",
            },
          ],
        };
      }
      return { data: [] };
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: { id: "msg-grp-out-1" },
    } as never);

    render(<ConversaGroupsView />);

    const textarea = (await screen.findByRole("textbox", {
      name: "Mensagem",
    })) as HTMLTextAreaElement;

    // Paridade integral com /crm/inbox: apenas + e Microfone à esquerda + Enviar à direita
    const moreBtn = screen.getByTestId("composer-more-options-btn");
    expect(moreBtn).toBeTruthy();
    expect(screen.getByRole("button", { name: "Mais opções" })).toBe(moreBtn);
    expect(screen.queryByRole("button", { name: "Anexar arquivo" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Escolher de Arquivos" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Compartilhar contato" })).toBeNull();
    expect(
      screen.getByRole("button", { name: "Gravar nota de voz" })
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Enviar" })).toBeTruthy();

    // Abre a barra horizontal flutuante acima ao clicar no + e fecha no Escape
    await user.click(moreBtn);
    const optionsBar = await screen.findByTestId("composer-more-options-bar");
    expect(
      within(optionsBar).getByRole("button", { name: "Anexar arquivo" })
    ).toBeTruthy();
    expect(
      within(optionsBar).getByRole("button", { name: "Escolher de Arquivos" })
    ).toBeTruthy();
    expect(
      within(optionsBar).getByRole("button", { name: "Compartilhar contato" })
    ).toBeTruthy();
    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByTestId("composer-more-options-bar")).toBeNull();
    });
    expect(textarea.placeholder).toBe(
      "Digite sua mensagem (Enter envia · Shift+Enter quebra linha)..."
    );
    expect(screen.queryByRole("textbox", { name: "Autor da mensagem" })).toBeNull();
    expect(screen.queryByRole("switch", { name: "Enviado pela equipe" })).toBeNull();

    // Envia mensagem pelo Enter com sender_name do usuário autenticado
    await user.type(textarea, "Segue atualização de obra{Enter}");

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/groups/grp-1/messages`,
        {
          body: "Segue atualização de obra",
          message_type: "text",
          sender_name: "Maurício Operador",
        }
      );
    });

    // Cola imagem com Ctrl+V -> abre palco de pré-visualização também sem Autor/Equipe
    await user.type(textarea, "Foto do quadro");
    const pngFile = new File(["fake-png"], "quadro.png", { type: "image/png" });
    fireEvent.paste(textarea, {
      clipboardData: {
        items: [
          {
            kind: "file",
            type: "image/png",
            getAsFile: () => pngFile,
          },
        ],
        files: [pngFile],
      },
    });

    expect(
      await screen.findByTestId("chat-attachment-preview-stage")
    ).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: "Autor da mensagem" })).toBeNull();
    expect(screen.queryByRole("switch", { name: "Enviado pela equipe" })).toBeNull();
    const captionArea = screen.getByRole("textbox", {
      name: "Legenda do anexo",
    }) as HTMLTextAreaElement;
    expect(captionArea.value).toBe("Foto do quadro");
  });
});
