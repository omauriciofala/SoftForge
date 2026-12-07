import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { ConversaFavoritesView } from "@/features/conversa_favorites/ConversaFavoritesView";
import type { ConversaFavoriteFolder } from "@/features/conversa_favorites/conversaFavoritesApi";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { ContactHistoryPage } from "@/features/conversa_contacts/ContactHistoryPage";
import { ConversaThreadAuditView } from "@/features/conversa_conversas/ConversaThreadAuditView";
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
        slug: "diretoria",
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
        slug: "clientes-vip",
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
            slug: body.name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""),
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
    expect(diretoriaLink.getAttribute("href")).toBe("/crm/favoritos/diretoria");
    expect(vipLink.getAttribute("href")).toBe("/crm/favoritos/clientes-vip");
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
      expect(window.location.pathname).toBe("/crm/favoritos/prioridade");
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

    // Clica em + Adicionar na sub-sidebar: oculta grp-1 (já na pasta) e mantém modal aberto após vincular grp-2
    await user.click(screen.getByTestId("conversa-favorites-add-group-btn"));
    await waitFor(() => {
      expect(
        screen.getByTestId("favorite-picker-add-group-grp-2")
      ).toBeInTheDocument();
    });
    expect(screen.queryByTestId("favorite-picker-add-group-grp-1")).toBeNull();
    await user.click(screen.getByTestId("favorite-picker-add-group-grp-2"));

    await waitFor(() => {
      expect(assignSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/favorites/folders/${folderGroup.id}/items`,
        { item_id: "grp-2" }
      );
      expect(screen.queryByTestId("favorite-picker-add-group-grp-2")).toBeNull();
    });
    expect(screen.getByTestId("favorite-picker-added-groups-count")).toHaveTextContent(
      "1 grupo adicionado"
    );
    await user.click(screen.getByRole("button", { name: "Concluir" }));
    await waitFor(() => {
      expect(screen.queryByText("Adicionar Grupo à Pasta")).toBeNull();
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

  it("redireciona /crm/favoritos/<uuid>?group=<uuid> com replace para slugs e sincroniza URL no rename", async () => {
    const user = userEvent.setup();
    const folderUuid = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
    const groupUuid = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";

    let activeFolder: ConversaFavoriteFolder = {
      id: folderUuid,
      workspace_id: mockWs.id,
      name: "Obras Giga+",
      slug: "obras-giga",
      target_type: "group",
      sort_order: 0,
      items_count: 1,
      unread_count: 0,
      created_at: "2026-11-24T10:00:00Z",
      updated_at: "2026-11-24T10:00:00Z",
    };

    const favGroup = {
      id: groupUuid,
      workspace_id: mockWs.id,
      group_jid: "120363000555@g.us",
      instance_name: "Comercial",
      subject: "Obras Centro",
      slug: "obras-centro",
      description: null,
      participant_count: 4,
      is_monitored: true,
      unread_count: 0,
      last_message_at: "2026-11-24T12:00:00Z",
      last_message_preview: "Tudo certo",
      favorite_folder_id: folderUuid,
      favorite_folder_name: "Obras Giga+",
      favorite_folder_slug: "obras-giga",
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/favorites/sidebar-summary")) {
        return {
          data: {
            inbox_unread_count: 0,
            groups_unread_count: 0,
            folders: [{ ...activeFolder }],
          },
        } as never;
      }
      if (url.includes("/conversa/favorites/folders")) {
        return { data: [{ ...activeFolder }] } as never;
      }
      if (url.includes("/conversa/groups")) {
        return { data: [{ ...favGroup }] } as never;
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
    vi.spyOn(AXIOS_INSTANCE, "patch").mockImplementation(async (url: string, body?: unknown) => {
      if (url.includes(`/conversa/favorites/folders/${folderUuid}`)) {
        const nextName = (body as { name?: string })?.name || "Obras Gerais";
        activeFolder = {
          ...activeFolder,
          name: nextName,
          slug: "obras-gerais",
        };
        return { data: { ...activeFolder } } as never;
      }
      return { data: {} } as never;
    });

    const replaceSpy = vi.spyOn(window.history, "replaceState");

    window.history.replaceState(null, "", `/crm/favoritos/${folderUuid}?group=${groupUuid}`);
    const favRender = renderWithQuery(
      <RouterProvider>
        <DashboardLayout />
        <ConversaFavoritesView />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/crm/favoritos/obras-giga");
      expect(window.location.search).toBe("?group=obras-centro");
    });
    expect(replaceSpy).toHaveBeenCalled();

    // Renomear a pasta ativa pela sidebar sincroniza /crm/favoritos/<novo-slug>
    const aside = screen.getByRole("complementary", { name: "Navegação principal" });
    await user.click(within(aside).getByRole("button", { name: "Renomear Obras Giga+" }));
    const renameInput = await screen.findByDisplayValue("Obras Giga+");
    fireEvent.change(renameInput, { target: { value: "Obras Gerais" } });
    fireEvent.click(screen.getByRole("button", { name: /^Salvar$/i }));

    await waitFor(() => {
      expect(window.location.pathname).toBe("/crm/favoritos/obras-gerais");
      expect(window.location.search).toBe("?group=obras-centro");
    });

    favRender.unmount();
  });

  it("emite ?thread=<codigo> e /crm/contatos/<slug>/historico e redireciona UUID legado com replace:true", async () => {
    const user = userEvent.setup();
    const contactUuid = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";
    const threadUuid1 = "dddddddd-dddd-4ddd-8ddd-dddddddddddd";
    const threadUuid2 = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee";

    const threadsList = [
      {
        id: threadUuid1,
        code: "CNV-0401",
        workspace_id: mockWs.id,
        contact_id: contactUuid,
        contact_name: "Ana Júlia Obras",
        contact_slug: "ana-julia-obras",
        contact_wa_identity: "5531999990001@s.whatsapp.net",
        contact_phone: "5531999990001",
        channel: "whatsapp",
        status: "open",
        unread_count: 0,
        is_test: false,
        ai_paused: false,
        window_open: true,
        last_message_at: "2026-11-25T10:00:00Z",
        last_message_preview: "Olá!",
        started_at: "2026-11-25T09:00:00Z",
        closed_at: null,
        messages_count: 1,
      },
      {
        id: threadUuid2,
        code: "CNV-0402",
        workspace_id: mockWs.id,
        contact_id: "ffffffff-ffff-4fff-8fff-ffffffffffff",
        contact_name: "Carlos Campo",
        contact_slug: "carlos-campo",
        contact_wa_identity: "5531999990002@s.whatsapp.net",
        contact_phone: "5531999990002",
        channel: "whatsapp",
        status: "open",
        unread_count: 0,
        is_test: false,
        ai_paused: false,
        window_open: true,
        last_message_at: "2026-11-25T11:00:00Z",
        last_message_preview: "Fechado",
        started_at: "2026-11-25T10:30:00Z",
        closed_at: null,
        messages_count: 1,
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.toLowerCase().includes("/conversa/threads/by-ref/cnv-0401")) {
        return { data: threadsList[0] } as never;
      }
      if (url.includes("/conversa/threads?")) {
        return { data: threadsList } as never;
      }
      if (url.includes(`/conversa/contacts/${contactUuid}/threads`) || url.includes("/conversa/contacts/ana-julia-obras/threads")) {
        return { data: [threadsList[0]] } as never;
      }
      if (url.includes(`/conversa/contacts/${contactUuid}`) || url.includes("/conversa/contacts/ana-julia-obras")) {
        return {
          data: {
            id: contactUuid,
            workspace_id: mockWs.id,
            name: "Ana Júlia Obras",
            slug: "ana-julia-obras",
            name_source: "manual",
            phone: "5531999990001",
            wa_identity: "5531999990001@s.whatsapp.net",
            channel: "whatsapp",
            source: "organico",
            ficha: {},
            created_at: "2026-11-25T09:00:00Z",
          },
        } as never;
      }
      if (url.includes("/conversa/agent/config")) {
        return { data: { is_enabled: true } } as never;
      }
      return { data: [] } as never;
    });

    // 1. ConversaInboxView normaliza ?thread=<uuid> -> ?thread=CNV-0401 e emite slug em clique
    window.history.replaceState(null, "", `/crm/inbox?thread=${threadUuid1}`);
    const inboxRender = renderWithQuery(
      <RouterProvider>
        <ConversaInboxView />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(window.location.search).toBe("?thread=CNV-0401");
    });

    const carlosItem = await screen.findByText("Carlos Campo");
    await user.click(carlosItem);
    await waitFor(() => {
      expect(window.location.search).toBe("?thread=CNV-0402");
    });
    inboxRender.unmount();

    // 2. ContactHistoryPage redireciona /crm/contatos/<uuid>/historico -> /crm/contatos/ana-julia-obras/historico
    window.history.replaceState(null, "", `/crm/contatos/${contactUuid}/historico`);
    const histRender = renderWithQuery(
      <RouterProvider>
        <ContactHistoryPage
          workspaceId={mockWs.id}
          contactId={contactUuid}
          onOpenActiveThread={vi.fn()}
        />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/crm/contatos/ana-julia-obras/historico");
    });
    histRender.unmount();

    // 3. ConversaThreadAuditView emite /crm/contatos/<slug>/historico e /crm/inbox?thread=<codigo>
    window.history.replaceState(null, "", "/crm/conversas/CNV-0401");
    const auditRender = renderWithQuery(
      <RouterProvider>
        <ConversaThreadAuditView />
      </RouterProvider>
    );

    const histBtn = await screen.findByRole("button", { name: /Histórico do Contato/i });
    await user.click(histBtn);
    await waitFor(() => {
      expect(window.location.pathname).toBe("/crm/contatos/ana-julia-obras/historico");
    });
    auditRender.unmount();

    window.history.replaceState(null, "", "/crm/conversas/CNV-0401");
    renderWithQuery(
      <RouterProvider>
        <ConversaThreadAuditView />
      </RouterProvider>
    );

    const openInboxBtn = await screen.findByRole("button", { name: /Abrir na Caixa de Entrada/i });
    await user.click(openInboxBtn);
    await waitFor(() => {
      expect(window.location.pathname).toBe("/crm/inbox");
      expect(window.location.search).toBe("?thread=CNV-0401");
    });
  });

  it("oculta grupos já na pasta ao abrir e permite adicionar múltiplos grupos em sequência mantendo o modal aberto", async () => {
    const user = userEvent.setup();
    const folderGroup: ConversaFavoriteFolder = {
      id: "folder-grp-multi",
      workspace_id: mockWs.id,
      name: "Chamados Giga",
      slug: "chamados-giga",
      target_type: "group",
      sort_order: 0,
      items_count: 1,
      unread_count: 0,
      created_at: "2026-12-07T10:00:00Z",
      updated_at: "2026-12-07T10:00:00Z",
    };

    const allGroups = [
      {
        id: "grp-1",
        workspace_id: mockWs.id,
        group_jid: "120363000111@g.us",
        instance_name: "NOC",
        subject: "Grupo Já Vinculado",
        description: null,
        participant_count: 4,
        is_monitored: false,
        unread_count: 0,
        last_message_at: "2026-12-07T10:00:00Z",
        last_message_preview: "Ativo",
        favorite_folder_id: folderGroup.id as string | null,
        favorite_folder_name: folderGroup.name as string | null,
      },
      {
        id: "grp-2",
        workspace_id: mockWs.id,
        group_jid: "120363000222@g.us",
        instance_name: "NOC",
        subject: "Grupo Fibra Norte",
        description: null,
        participant_count: 8,
        is_monitored: true,
        unread_count: 0,
        last_message_at: "2026-12-07T11:00:00Z",
        last_message_preview: "Link OK",
        favorite_folder_id: null as string | null,
        favorite_folder_name: null as string | null,
      },
      {
        id: "grp-3",
        workspace_id: mockWs.id,
        group_jid: "120363000333@g.us",
        instance_name: "Comercial",
        subject: "Grupo Fibra Sul",
        description: null,
        participant_count: 6,
        is_monitored: true,
        unread_count: 0,
        last_message_at: "2026-12-07T11:30:00Z",
        last_message_preview: "Chamado aberto",
        favorite_folder_id: "other-folder" as string | null,
        favorite_folder_name: "Outra Pasta" as string | null,
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/favorites/folders")) {
        return { data: [folderGroup] } as never;
      }
      if (url.includes("/conversa/groups?") && url.includes("include_favorites=true")) {
        return { data: allGroups.map((g) => ({ ...g })) } as never;
      }
      if (
        url.includes("/conversa/groups?") &&
        url.includes(`favorite_folder_id=${folderGroup.id}`)
      ) {
        return {
          data: allGroups.filter((g) => g.favorite_folder_id === folderGroup.id),
        } as never;
      }
      if (url.includes("/messages") || url.includes("/participants")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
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

    window.history.replaceState(null, "", `/crm/favoritos/${folderGroup.slug}`);
    renderWithQuery(
      <RouterProvider>
        <ConversaGroupsView favoriteFolder={folderGroup} />
      </RouterProvider>
    );

    await user.click(await screen.findByTestId("conversa-favorites-add-group-btn"));

    const dialog = await screen.findByRole("dialog");
    await waitFor(() => {
      expect(within(dialog).getByTestId("favorite-picker-add-group-grp-2")).toBeInTheDocument();
      expect(within(dialog).getByTestId("favorite-picker-add-group-grp-3")).toBeInTheDocument();
    });
    expect(within(dialog).queryByTestId("favorite-picker-add-group-grp-1")).toBeNull();
    expect(within(dialog).queryByText("Grupo Já Vinculado")).toBeNull();

    // 1º grupo adicionado -> desaparece imediatamente e modal segue aberto
    await user.click(screen.getByTestId("favorite-picker-add-group-grp-2"));
    await waitFor(() => {
      expect(screen.queryByTestId("favorite-picker-add-group-grp-2")).toBeNull();
    });
    expect(screen.getByText("Adicionar Grupo à Pasta")).toBeInTheDocument();
    expect(screen.getByTestId("favorite-picker-add-group-grp-3")).toBeInTheDocument();
    expect(screen.getByTestId("favorite-picker-added-groups-count")).toHaveTextContent(
      "1 grupo adicionado"
    );

    // 2º grupo adicionado em sequência -> desaparece e exibe estado vazio + contador 2
    await user.click(screen.getByTestId("favorite-picker-add-group-grp-3"));
    await waitFor(() => {
      expect(screen.queryByTestId("favorite-picker-add-group-grp-3")).toBeNull();
    });
    expect(assignSpy).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId("favorite-picker-added-groups-count")).toHaveTextContent(
      "2 grupos adicionados"
    );
    expect(
      screen.getByText("Todos os grupos disponíveis já estão nesta pasta.")
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Concluir" }));
    await waitFor(() => {
      expect(screen.queryByText("Adicionar Grupo à Pasta")).toBeNull();
    });
  });

  it("oculta contatos já na pasta ao abrir e permite adicionar múltiplos contatos em sequência no modal Adicionar Contato à Pasta", async () => {
    const user = userEvent.setup();
    const folderContact: ConversaFavoriteFolder = {
      id: "folder-cnt-multi",
      workspace_id: mockWs.id,
      name: "Operadoras Parceiras",
      slug: "operadoras-parceiras",
      target_type: "contact",
      sort_order: 0,
      items_count: 1,
      unread_count: 0,
      created_at: "2026-12-07T10:00:00Z",
      updated_at: "2026-12-07T10:00:00Z",
    };

    const allContacts = [
      {
        id: "cnt-1",
        workspace_id: mockWs.id,
        name: "Contato Já Na Pasta",
        name_source: "manual",
        phone: "5511999990001",
        wa_identity: "5511999990001@s.whatsapp.net",
        channel: "whatsapp",
        ficha: {},
        favorite_folder_id: folderContact.id as string | null,
        favorite_folder_name: folderContact.name as string | null,
      },
      {
        id: "cnt-2",
        workspace_id: mockWs.id,
        name: "Contato NOC Giga",
        name_source: "manual",
        phone: "5511999990002",
        wa_identity: "5511999990002@s.whatsapp.net",
        channel: "whatsapp",
        ficha: {},
        favorite_folder_id: null as string | null,
        favorite_folder_name: null as string | null,
      },
      {
        id: "cnt-3",
        workspace_id: mockWs.id,
        name: "Contato Engenharia Giga",
        name_source: "manual",
        phone: "5511999990003",
        wa_identity: "5511999990003@s.whatsapp.net",
        channel: "whatsapp",
        ficha: {},
        favorite_folder_id: "other-cnt-folder" as string | null,
        favorite_folder_name: "Outra Pasta" as string | null,
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes(`/conversa/favorites/folders/${folderContact.id}/contacts`)) {
        return {
          data: allContacts
            .filter((c) => c.favorite_folder_id === folderContact.id)
            .map((c) => ({
              contact_id: c.id,
              contact_name: c.name,
              contact_wa_identity: c.wa_identity,
              contact_phone: c.phone,
              contact_person_id: null,
              contact_person_name: null,
              channel: c.channel,
              thread_id: `thr-${c.id}`,
              thread_code: "CNV-0201",
              status: "open",
              unread_count: 0,
              ai_paused: false,
              window_open: true,
              last_inbound_at: "2026-12-07T09:00:00Z",
              last_message_at: "2026-12-07T09:05:00Z",
              last_message_preview: "Olá",
              last_message_direction: "inbound",
              last_message_status: "delivered",
              started_at: "2026-12-07T08:00:00Z",
              closed_at: null,
              messages_count: 1,
              contact_favorite_folder_id: folderContact.id,
              contact_favorite_folder_name: folderContact.name,
            })),
        } as never;
      }
      if (url.includes("/conversa/favorites/folders")) {
        return { data: [folderContact] } as never;
      }
      if (url.endsWith("/conversa/contacts") || url.includes("/conversa/contacts?")) {
        return { data: allContacts.map((c) => ({ ...c })) } as never;
      }
      if (url.includes("/conversa/agent/config")) {
        return { data: { is_enabled: true } } as never;
      }
      return { data: [] } as never;
    });

    const assignSpy = vi
      .spyOn(AXIOS_INSTANCE, "post")
      .mockImplementation(async (url: string, payload?: unknown) => {
        if (url.includes(`/conversa/favorites/folders/${folderContact.id}/items`)) {
          const itemId = (payload as { item_id: string }).item_id;
          const target = allContacts.find((c) => c.id === itemId);
          if (target) {
            target.favorite_folder_id = folderContact.id;
            target.favorite_folder_name = folderContact.name;
          }
          return { data: folderContact } as never;
        }
        return { data: {} } as never;
      });

    window.history.replaceState(null, "", `/crm/favoritos/${folderContact.slug}`);
    renderWithQuery(
      <RouterProvider>
        <ConversaInboxView favoriteFolder={folderContact} />
      </RouterProvider>
    );

    await user.click(await screen.findByTestId("conversa-favorites-add-contact-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("favorite-picker-add-contact-cnt-2")).toBeInTheDocument();
      expect(screen.getByTestId("favorite-picker-add-contact-cnt-3")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("favorite-picker-add-contact-cnt-1")).toBeNull();

    // 1º contato adicionado -> desaparece imediatamente e modal permanece aberto
    await user.click(screen.getByTestId("favorite-picker-add-contact-cnt-2"));
    await waitFor(() => {
      expect(screen.queryByTestId("favorite-picker-add-contact-cnt-2")).toBeNull();
    });
    expect(screen.getByText("Adicionar Contato à Pasta")).toBeInTheDocument();
    expect(screen.getByTestId("favorite-picker-add-contact-cnt-3")).toBeInTheDocument();
    expect(screen.getByTestId("favorite-picker-added-contacts-count")).toHaveTextContent(
      "1 contato adicionado"
    );

    // 2º contato adicionado em sequência
    await user.click(screen.getByTestId("favorite-picker-add-contact-cnt-3"));
    await waitFor(() => {
      expect(screen.queryByTestId("favorite-picker-add-contact-cnt-3")).toBeNull();
    });
    expect(assignSpy).toHaveBeenCalledTimes(2);
    expect(screen.getByTestId("favorite-picker-added-contacts-count")).toHaveTextContent(
      "2 contatos adicionados"
    );
    expect(
      screen.getByText("Todos os contatos disponíveis já estão nesta pasta.")
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Concluir" }));
    await waitFor(() => {
      expect(screen.queryByText("Adicionar Contato à Pasta")).toBeNull();
    });
  });
});
