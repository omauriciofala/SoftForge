import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { ConversaFavoritesView } from "@/features/conversa_favorites/ConversaFavoritesView";
import type { ConversaFavoriteFolder } from "@/features/conversa_favorites/conversaFavoritesApi";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { DashboardLayout } from "@/features/dashboard/DashboardLayout";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs: {
  id: string;
  name: string;
  slug: string;
  owner_id: string;
  role: "owner" | "admin" | "member" | "viewer";
  created_at: string;
} = {
  id: "ws-fav-1",
  name: "Workspace Favoritos",
  slug: "ws-fav",
  owner_id: "u-1",
  role: "owner",
  created_at: "2026-11-24T10:00:00Z",
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
}));

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u-1", full_name: "Operador CRM", email: "op@sf.com" },
    logout: vi.fn(),
  }),
  useOptionalAuth: () => ({
    user: { id: "u-1", full_name: "Operador CRM", email: "op@sf.com" },
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    refreshUser: vi.fn(),
    updateUser: vi.fn(),
  }),
}));

vi.mock("@/core/theme", () => ({
  useTheme: () => ({ activeTheme: null }),
}));

vi.mock("@/core/i18n", () => ({
  LanguageSwitcher: () => <div data-testid="mock-lang-switcher" />,
}));

vi.mock("@/features/notifications/NotificationBell", () => ({
  NotificationBell: () => <div data-testid="mock-notif-bell" />,
}));

function renderWithQuery(ui: React.ReactElement) {
  const client = new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0 },
    },
  });
  return render(
    <QueryClientProvider client={client}>{ui}</QueryClientProvider>
  );
}

describe("LX6-28B — Favoritos na sidebar do CRM (Grupos e Contatos)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    mockWs.role = "owner";
  });

  afterEach(() => {
    cleanup();
  });

  it("exibe seção FAVORITOS no final da sidebar com contadores, aplica RBAC (owner/admin vs member) e cria nova pasta", async () => {
    const user = userEvent.setup();
    const folders: ConversaFavoriteFolder[] = [
      {
        id: "folder-grp-1",
        workspace_id: mockWs.id,
        name: "Diretoria",
        target_type: "group",
        sort_order: 0,
        items_count: 1,
        unread_count: 4,
        created_at: "2026-11-24T10:00:00Z",
        updated_at: "2026-11-24T10:00:00Z",
      },
      {
        id: "folder-cnt-1",
        workspace_id: mockWs.id,
        name: "Clientes VIP",
        target_type: "contact",
        sort_order: 1,
        items_count: 2,
        unread_count: 7,
        created_at: "2026-11-24T10:05:00Z",
        updated_at: "2026-11-24T10:05:00Z",
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/favorites/sidebar-summary")) {
        return {
          data: {
            inbox_unread_count: 12,
            groups_unread_count: 5,
            folders: [...folders],
          },
        } as never;
      }
      if (url.includes("/conversa/favorites/folders")) {
        return { data: [...folders] } as never;
      }
      if (url.includes("/conversa/agent/config")) {
        return { data: { is_enabled: true } } as never;
      }
      if (url.includes("/session-tabs")) {
        return { data: { tabs: [] } } as never;
      }
      return { data: [] } as never;
    });
    vi.spyOn(AXIOS_INSTANCE, "put").mockResolvedValue({ data: {} } as never);
    const postSpy = vi
      .spyOn(AXIOS_INSTANCE, "post")
      .mockImplementation(async (url: string, payload?: unknown) => {
        if (url.includes("/conversa/favorites/folders")) {
          const body = payload as { name: string; target_type: "group" | "contact" };
          const created: ConversaFavoriteFolder = {
            id: "folder-new-1",
            workspace_id: mockWs.id,
            name: body.name,
            target_type: body.target_type,
            sort_order: 2,
            items_count: 0,
            unread_count: 0,
            created_at: "2026-11-24T10:10:00Z",
            updated_at: "2026-11-24T10:10:00Z",
          };
          folders.push(created);
          return { data: created } as never;
        }
        return { data: {} } as never;
      });

    window.history.replaceState(null, "", "/crm/inbox");
    const ownerRender = renderWithQuery(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );

    const aside = screen.getByRole("complementary", { name: "Navegação principal" });

    await waitFor(() => {
      expect(within(aside).getByText("Diretoria")).toBeInTheDocument();
      expect(within(aside).getByText("Clientes VIP")).toBeInTheDocument();
    });

    const sectionLabels = within(aside)
      .getAllByTestId("primary-sidebar-section-label")
      .map((el) => el.textContent);
    expect(sectionLabels).toEqual([
      "Atendimento",
      "Comercial",
      "Inteligência",
      "Favoritos",
    ]);

    const inboxLink = within(aside).getByRole("link", { name: /Caixa de Entrada/i });
    const groupsLink = within(aside).getByRole("link", { name: /Grupos/i });
    const diretoriaLink = within(aside).getByRole("link", { name: /Diretoria/i });
    const vipLink = within(aside).getByRole("link", { name: /Clientes VIP/i });

    expect(inboxLink).toHaveTextContent("12");
    expect(groupsLink).toHaveTextContent("5");
    expect(diretoriaLink.getAttribute("href")).toBe("/crm/favoritos/folder-grp-1");
    expect(vipLink.getAttribute("href")).toBe("/crm/favoritos/folder-cnt-1");
    expect(within(aside).getByText("4")).toBeInTheDocument();
    expect(within(aside).getByText("7")).toBeInTheDocument();

    // Owner vê botão + Criar Pasta e ações Renomear/Excluir
    const createBtn = within(aside).getByRole("button", {
      name: "Criar Pasta de Favoritos",
    });
    expect(
      within(aside).getByRole("button", { name: "Renomear Diretoria" })
    ).toBeInTheDocument();
    expect(
      within(aside).getByRole("button", { name: "Excluir Diretoria" })
    ).toBeInTheDocument();

    await user.click(createBtn);
    await user.type(
      screen.getByTestId("favorite-folder-name-input"),
      "Prioridade"
    );
    await user.click(screen.getByTestId("favorite-folder-type-contact"));
    await user.click(screen.getByTestId("favorite-folder-create-submit"));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/favorites/folders`,
        { name: "Prioridade", target_type: "contact" }
      );
      expect(window.location.pathname).toBe("/crm/favoritos/folder-new-1");
    });

    ownerRender.unmount();

    // Member NÃO vê botão + nem ações Renomear/Excluir nas pastas
    mockWs.role = "member";
    window.history.replaceState(null, "", "/crm/inbox");
    const memberRender = renderWithQuery(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );

    const memberAside = screen.getByRole("complementary", {
      name: "Navegação principal",
    });
    await waitFor(() => {
      expect(within(memberAside).getByText("Diretoria")).toBeInTheDocument();
    });
    expect(
      within(memberAside).queryByRole("button", {
        name: "Criar Pasta de Favoritos",
      })
    ).toBeNull();
    expect(
      within(memberAside).queryByRole("button", { name: "Renomear Diretoria" })
    ).toBeNull();
    expect(
      within(memberAside).queryByRole("button", { name: "Excluir Diretoria" })
    ).toBeNull();

    memberRender.unmount();
  });

  it("remove grupo da lista de /crm/grupos ao favoritar pela Ficha e oculta Encerrar na pasta com + Adicionar", async () => {
    const user = userEvent.setup();
    const folderGroup: ConversaFavoriteFolder = {
      id: "folder-grp-1",
      workspace_id: mockWs.id,
      name: "Diretoria",
      target_type: "group",
      sort_order: 0,
      items_count: 1,
      unread_count: 1,
      created_at: "2026-11-24T10:00:00Z",
      updated_at: "2026-11-24T10:00:00Z",
    };

    const allGroups = [
      {
        id: "grp-1",
        workspace_id: mockWs.id,
        group_jid: "120363000111@g.us",
        instance_name: "Comercial",
        subject: "Grupo Diretoria SP",
        description: null,
        participant_count: 8,
        is_monitored: true,
        unread_count: 1,
        last_message_at: "2026-11-24T12:00:00Z",
        last_message_preview: "Relatório pronto",
        favorite_folder_id: null as string | null,
        favorite_folder_name: null as string | null,
      },
      {
        id: "grp-2",
        workspace_id: mockWs.id,
        group_jid: "120363000222@g.us",
        instance_name: "Comercial",
        subject: "Grupo Suporte Geral",
        description: null,
        participant_count: 12,
        is_monitored: true,
        unread_count: 0,
        last_message_at: "2026-11-24T11:00:00Z",
        last_message_preview: "Bom dia",
        favorite_folder_id: null as string | null,
        favorite_folder_name: null as string | null,
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/favorites/folders")) {
        return { data: [folderGroup] } as never;
      }
      if (url.includes("/conversa/groups?") && url.includes("include_favorites=true")) {
        return { data: [...allGroups] } as never;
      }
      if (
        url.includes("/conversa/groups?") &&
        url.includes(`favorite_folder_id=${folderGroup.id}`)
      ) {
        return {
          data: allGroups.filter((g) => g.favorite_folder_id === folderGroup.id),
        } as never;
      }
      if (url.endsWith("/conversa/groups")) {
        return {
          data: allGroups.filter((g) => g.favorite_folder_id === null),
        } as never;
      }
      if (url.includes("/messages")) {
        return { data: [] } as never;
      }
      if (url.includes("/participants")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
    });

    const patchSpy = vi
      .spyOn(AXIOS_INSTANCE, "patch")
      .mockImplementation(async (url: string, payload?: unknown) => {
        const body = payload as { favorite_folder_id?: string | null };
        const matched = allGroups.find((g) => url.endsWith(`/groups/${g.id}`));
        if (matched && "favorite_folder_id" in body) {
          matched.favorite_folder_id = body.favorite_folder_id ?? null;
          matched.favorite_folder_name = body.favorite_folder_id
            ? folderGroup.name
            : null;
          return { data: { ...matched } } as never;
        }
        return { data: {} } as never;
      });

    const assignSpy = vi
      .spyOn(AXIOS_INSTANCE, "post")
      .mockImplementation(async (url: string, payload?: unknown) => {
        if (url.includes(`/conversa/favorites/folders/${folderGroup.id}/items`)) {
          const itemId = (payload as { item_id: string }).item_id;
          const target = allGroups.find((g) => g.id === itemId);
          if (target) {
            target.favorite_folder_id = folderGroup.id;
            target.favorite_folder_name = folderGroup.name;
          }
          return { data: folderGroup } as never;
        }
        return { data: {} } as never;
      });

    window.history.replaceState(null, "", "/crm/grupos");
    const normalRender = renderWithQuery(
      <RouterProvider>
        <ConversaGroupsView />
      </RouterProvider>
    );

    const sidebar = await screen.findByRole("complementary", {
      name: "Sub-sidebar de grupos de WhatsApp",
    });
    await waitFor(() => {
      expect(within(sidebar).getByText("Grupo Diretoria SP")).toBeInTheDocument();
      expect(within(sidebar).getByText("Grupo Suporte Geral")).toBeInTheDocument();
    });

    await user.click(
      screen.getByRole("button", { name: "Alternar painel da Ficha do Grupo" })
    );

    const favSection = await screen.findByTestId("group-ficha-favorite-section");
    const combobox = within(favSection).getByRole("combobox");
    await user.click(combobox);
    await user.click(within(favSection).getByText("Diretoria"));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/groups/grp-1`,
        { favorite_folder_id: folderGroup.id }
      );
      expect(within(sidebar).queryByText("Grupo Diretoria SP")).toBeNull();
    });

    normalRender.unmount();

    // Agora abre a pasta de favoritos /crm/favoritos/folder-grp-1 via ConversaFavoritesView
    window.history.replaceState(null, "", `/crm/favoritos/${folderGroup.id}`);
    const favRender = renderWithQuery(
      <RouterProvider>
        <ConversaFavoritesView />
      </RouterProvider>
    );

    const favSidebar = await screen.findByRole("complementary", {
      name: "Sub-sidebar de grupos de WhatsApp",
    });
    await waitFor(() => {
      expect(within(favSidebar).getByText("Grupo Diretoria SP")).toBeInTheDocument();
    });
    expect(screen.queryByRole("button", { name: "Encerrar" })).toBeNull();

    await user.click(
      screen.getByRole("button", { name: "Alternar painel da Ficha do Grupo" })
    );
    expect(
      screen.queryByRole("switch", {
        name: "Monitorar grupo na sub-sidebar ativa",
      })
    ).toBeNull();

    // Clica em + Adicionar na sub-sidebar e vincula Grupo Suporte Geral
    await user.click(screen.getByTestId("conversa-favorites-add-group-btn"));
    await waitFor(() => {
      expect(
        screen.getByTestId("favorite-picker-add-group-grp-2")
      ).toBeInTheDocument();
    });
    await user.click(screen.getByTestId("favorite-picker-add-group-grp-2"));

    await waitFor(() => {
      expect(assignSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/favorites/folders/${folderGroup.id}/items`,
        { item_id: "grp-2" }
      );
    });

    favRender.unmount();
  });

  it("exibe contato encerrado na pasta sem botão Encerrar e reabre via POST /conversa/threads ao enviar mensagem", async () => {
    const user = userEvent.setup();
    const folderContact: ConversaFavoriteFolder = {
      id: "folder-cnt-1",
      workspace_id: mockWs.id,
      name: "Clientes VIP",
      target_type: "contact",
      sort_order: 0,
      items_count: 1,
      unread_count: 0,
      created_at: "2026-11-24T10:00:00Z",
      updated_at: "2026-11-24T10:00:00Z",
    };

    let currentThreadState = {
      contact_id: "cnt-1",
      contact_name: "Maria VIP",
      contact_wa_identity: "5511999990001@s.whatsapp.net",
      contact_phone: "5511999990001",
      contact_person_id: null,
      contact_person_name: null,
      channel: "whatsapp",
      thread_id: "thr-closed-1",
      thread_code: "CNV-0101",
      status: "resolved",
      unread_count: 0,
      ai_paused: false,
      window_open: true,
      last_inbound_at: "2026-11-24T09:00:00Z",
      last_message_at: "2026-11-24T09:05:00Z",
      last_message_preview: "Atendimento concluído",
      last_message_direction: "outbound",
      last_message_status: "read",
      started_at: "2026-11-24T08:00:00Z",
      closed_at: "2026-11-24T09:10:00Z",
      messages_count: 3,
      contact_favorite_folder_id: folderContact.id,
      contact_favorite_folder_name: folderContact.name,
    };

    const callOrder: string[] = [];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes(`/conversa/favorites/folders/${folderContact.id}/contacts`)) {
        return { data: [{ ...currentThreadState }] } as never;
      }
      if (url.includes("/conversa/favorites/folders")) {
        return { data: [folderContact] } as never;
      }
      if (url.includes("/conversa/contacts/cnt-1")) {
        return {
          data: {
            id: "cnt-1",
            workspace_id: mockWs.id,
            name: "Maria VIP",
            name_source: "manual",
            phone: "5511999990001",
            wa_identity: "5511999990001@s.whatsapp.net",
            channel: "whatsapp",
            ficha: {},
            favorite_folder_id: folderContact.id,
            favorite_folder_name: folderContact.name,
          },
        } as never;
      }
      if (url.includes("/messages")) {
        return { data: [] } as never;
      }
      if (url.includes("/conversa/agent/config")) {
        return { data: { is_enabled: true } } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi
      .spyOn(AXIOS_INSTANCE, "post")
      .mockImplementation(async (url: string) => {
        if (url.endsWith("/conversa/threads")) {
          callOrder.push("POST /conversa/threads");
          currentThreadState = {
            ...currentThreadState,
            thread_id: "thr-reopened-2",
            thread_code: "CNV-0102",
            status: "open",
            closed_at: null as unknown as string,
          };
          return {
            data: {
              id: "thr-reopened-2",
              code: "CNV-0102",
              workspace_id: mockWs.id,
              contact_id: "cnt-1",
              contact_name: "Maria VIP",
              contact_wa_identity: "5511999990001@s.whatsapp.net",
              contact_phone: "5511999990001",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              contact_favorite_folder_id: folderContact.id,
              contact_favorite_folder_name: folderContact.name,
            },
          } as never;
        }
        if (url.includes("/conversa/threads/thr-reopened-2/messages")) {
          callOrder.push("POST /conversa/threads/thr-reopened-2/messages");
          return {
            data: {
              id: "msg-new-1",
              thread_id: "thr-reopened-2",
              direction: "outbound",
              sender_type: "operator",
              message_type: "text",
              body: "Retomando seu atendimento",
              status: "sent",
              created_at: "2026-11-24T12:30:00Z",
            },
          } as never;
        }
        return { data: {} } as never;
      });

    window.history.replaceState(null, "", `/crm/favoritos/${folderContact.id}`);
    renderWithQuery(
      <RouterProvider>
        <ConversaInboxView favoriteFolder={folderContact} />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(
        screen.getByTestId("favorite-contact-closed-status")
      ).toHaveTextContent("Encerrado");
    });

    expect(screen.queryByRole("button", { name: "Encerrar" })).toBeNull();

    const textarea = screen.getByPlaceholderText(
      /Digite sua mensagem/i
    );
    await user.type(textarea, "Retomando seu atendimento");
    fireEvent.keyDown(textarea, { key: "Enter", code: "Enter", shiftKey: false });

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/threads`,
        { contact_id: "cnt-1", channel: "whatsapp" }
      );
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/threads/thr-reopened-2/messages`,
        expect.objectContaining({
          body: "Retomando seu atendimento",
          message_type: "text",
        })
      );
    });
    expect(callOrder).toEqual([
      "POST /conversa/threads",
      "POST /conversa/threads/thr-reopened-2/messages",
    ]);
  });
});
