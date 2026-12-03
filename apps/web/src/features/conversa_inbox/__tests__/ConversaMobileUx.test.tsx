import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ChatComposer } from "@/components/ui/chat-composer";
import { ConversaContactsView } from "@/features/conversa_contacts/ConversaContactsView";
import { ConversaFavoritesView } from "@/features/conversa_favorites/ConversaFavoritesView";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { MobileShell, MobileViewportContext } from "@/features/dashboard/MobileShell";
import {
  getMobileNavFeaturesForApp,
  getRegisteredApps,
  getRegisteredFeatures,
} from "@/features/registry";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-mob-conversa-1",
  name: "Workspace Mobile",
  slug: "ws-mob",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
};

const mockNavigate = vi.fn();
const mockRouterState = {
  pathname: "/crm/inbox",
  search: "",
  segments: ["crm", "inbox"],
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
    setActiveWorkspaceId: vi.fn(),
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: mockRouterState.pathname,
    search: mockRouterState.search,
    segments: mockRouterState.segments,
    navigate: mockNavigate,
  }),
}));

vi.mock("@/core/theme", () => ({
  useTheme: () => ({
    activeTheme: null,
    themes: [],
    loading: false,
    setActiveTheme: vi.fn(),
    refreshThemes: vi.fn(),
  }),
}));

function setViewportWidth(width: number) {
  Object.defineProperty(window, "innerWidth", {
    configurable: true,
    writable: true,
    value: width,
  });
  window.dispatchEvent(new Event("resize"));
}

describe("39Z-J7U — App Conversa Mobile-First (4 Abas, Chat 100dvh, Favoritos e Contatos)", () => {
  const registeredApps = getRegisteredApps();
  const registeredFeatures = getRegisteredFeatures();
  const conversaApp = registeredApps.find((a) => a.id === "conversa")!;
  const inboxFeature = registeredFeatures.find((f) => f.id === "conversa_inbox");
  const groupsFeature = registeredFeatures.find((f) => f.id === "conversa_groups");

  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    mockRouterState.pathname = "/crm/inbox";
    mockRouterState.search = "";
    mockRouterState.segments = ["crm", "inbox"];
    setViewportWidth(390);
    Element.prototype.scrollIntoView = vi.fn();
  });

  it("expõe as 4 abas do App Conversa na barra inferior mobile e oculta o chrome no modo chat fullscreen", async () => {
    const mobileTabs = getMobileNavFeaturesForApp("conversa");
    expect(mobileTabs.map((item) => item.id)).toEqual([
      "conversa_inbox",
      "conversa_groups",
      "conversa_favorites",
      "conversa_contacts",
    ]);

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads?") || url.endsWith("/conversa/threads")) {
        return {
          data: [
            {
              id: "thr-1",
              code: "THR-1",
              contact_id: "ct-1",
              contact_name: "Maria Mobile",
              contact_phone: "+5511999990000",
              contact_wa_identity: "5511999990000@s.whatsapp.net",
              channel: "whatsapp",
              status: "open",
              unread_count: 2,
              window_open: true,
              last_message_preview: "Oi!",
              last_message_at: "2026-11-28T10:00:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/messages")) {
        return { data: [] } as never;
      }
      if (url.includes("/contacts/ct-1")) {
        return {
          data: {
            id: "ct-1",
            name: "Maria Mobile",
            phone: "+5511999990000",
            wa_identity: "5511999990000@s.whatsapp.net",
            channel: "whatsapp",
            ficha: {},
          },
        } as never;
      }
      return { data: [] } as never;
    });

    render(
      <MobileShell
        activeAppId="conversa"
        activeAppMeta={conversaApp}
        activeFeature={inboxFeature}
        registeredApps={registeredApps}
        accessibleFeatures={registeredFeatures}
        navigate={mockNavigate}
      >
        <ConversaInboxView />
      </MobileShell>
    );

    const bottomNav = screen.getByRole("navigation", { name: "Navegação mobile" });
    expect(bottomNav).toHaveTextContent("Conversas");
    expect(bottomNav).toHaveTextContent("Grupos");
    expect(bottomNav).toHaveTextContent("Favoritos");
    expect(bottomNav).toHaveTextContent("Contatos");

    // No mobile, inicia na lista sem abrir conversa automaticamente
    await waitFor(() => {
      expect(screen.getByText("Maria Mobile")).toBeInTheDocument();
    });
    expect(
      screen.queryByRole("button", { name: "Voltar para a lista de conversas" })
    ).not.toBeInTheDocument();

    // Tocar na conversa abre em 100dvh ocultando barra inferior e topo global
    fireEvent.click(screen.getByText("Maria Mobile"));

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "Voltar para a lista de conversas" })
      ).toBeInTheDocument();
    });
    expect(screen.getByTestId("inbox-mobile-header-menu")).toBeInTheDocument();
    expect(
      screen.queryByRole("navigation", { name: "Navegação mobile" })
    ).not.toBeInTheDocument();

    // Abre menu [⋮] estilo WhatsApp do cabeçalho mobile
    fireEvent.click(screen.getByRole("button", { name: "Ações da conversa" }));
    expect(await screen.findByText("Ver Ficha")).toBeInTheDocument();
    expect(screen.getByText("Encerrar conversa")).toBeInTheDocument();

    // Abrir Ficha de Qualificação em overlay fullscreen mobile
    fireEvent.click(
      screen.getByRole("button", { name: "Abrir Ficha de Maria Mobile" })
    );
    const fichaAside = await screen.findByLabelText("Ficha de Qualificação do Contato");
    expect(fichaAside.className).toContain("max-md:inset-0");
    expect(fichaAside.className).toContain("max-md:z-50");

    // Clicar em Voltar retorna à lista e reexibe barra inferior
    fireEvent.click(screen.getByRole("button", { name: "Voltar para a lista de conversas" }));
    await waitFor(() => {
      expect(
        screen.getByRole("navigation", { name: "Navegação mobile" })
      ).toBeInTheDocument();
    });
  });

  it("exibe Grupos mobile sem auto-abertura, oculta chrome ao entrar no grupo e abre Ficha em overlay", async () => {
    mockRouterState.pathname = "/crm/grupos";
    mockRouterState.segments = ["crm", "grupos"];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups?") || url.endsWith("/conversa/groups")) {
        return {
          data: [
            {
              id: "grp-1",
              slug: "grp-1",
              subject: "Grupo Comercial Mobile",
              wa_group_jid: "1203630001@g.us",
              is_monitored: true,
              unread_count: 1,
              participant_count: 4,
              last_message_preview: "Bom dia equipe",
              last_message_at: "2026-11-28T10:00:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/messages") || url.includes("/participants")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
    });

    render(
      <MobileShell
        activeAppId="conversa"
        activeAppMeta={conversaApp}
        activeFeature={groupsFeature}
        registeredApps={registeredApps}
        accessibleFeatures={registeredFeatures}
        navigate={mockNavigate}
      >
        <ConversaGroupsView />
      </MobileShell>
    );

    await waitFor(() => {
      expect(screen.getByText("Grupo Comercial Mobile")).toBeInTheDocument();
    });
    expect(
      screen.queryByRole("button", { name: "Voltar para a lista de grupos" })
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByText("Grupo Comercial Mobile"));

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: "Voltar para a lista de grupos" })
      ).toBeInTheDocument();
    });
    expect(screen.getByTestId("groups-mobile-header-menu")).toBeInTheDocument();
    expect(
      screen.queryByRole("navigation", { name: "Navegação mobile" })
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Ações do grupo" }));
    expect(await screen.findByText("Ver Ficha")).toBeInTheDocument();
    expect(screen.getByText("Encerrar grupo")).toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", { name: "Abrir Ficha do grupo Grupo Comercial Mobile" })
    );
    const groupFicha = await screen.findByLabelText("Ficha do Grupo");
    expect(groupFicha.className).toContain("max-md:inset-0");
    expect(groupFicha.className).toContain("max-md:z-50");
  });

  it("exibe seletor/lista de pastas em ConversaFavoritesView no mobile sem pasta selecionada", async () => {
    mockRouterState.pathname = "/crm/favoritos";
    mockRouterState.segments = ["crm", "favoritos"];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/favorites/folders")) {
        return {
          data: [
            {
              id: "fold-1",
              slug: "clientes-vip",
              name: "Clientes VIP",
              target_type: "contact",
              sort_order: 1,
            },
            {
              id: "fold-2",
              slug: "grupos-suporte",
              name: "Grupos Suporte",
              target_type: "group",
              sort_order: 2,
            },
          ],
        } as never;
      }
      return { data: [] } as never;
    });

    render(
      <MobileViewportContext.Provider
        value={{ isMobileFullscreen: false, setMobileFullscreen: vi.fn() }}
      >
        <ConversaFavoritesView />
      </MobileViewportContext.Provider>
    );

    const foldersContainer = await screen.findByTestId("mobile-favorites-folders");
    expect(foldersContainer).toHaveTextContent("Clientes VIP");
    expect(foldersContainer).toHaveTextContent("Grupos Suporte");

    fireEvent.click(screen.getByText("Clientes VIP"));
    expect(mockNavigate).toHaveBeenCalledWith("/crm/favoritos/clientes-vip");
  });

  it("renderiza ConversaContactsView em cards tocáveis no mobile e tabela no desktop", async () => {
    mockRouterState.pathname = "/crm/contatos";
    mockRouterState.segments = ["crm", "contatos"];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/contacts")) {
        return {
          data: [
            {
              id: "ct-mob-1",
              name: "Carlos Contato",
              name_source: "manual",
              phone: "+5511988887777",
              wa_identity: "5511988887777@s.whatsapp.net",
              channel: "whatsapp",
              person_name: "Carlos Silva",
              ficha: { cidade: "São Paulo" },
            },
          ],
        } as never;
      }
      return { data: [] } as never;
    });

    const { rerender } = render(
      <MobileViewportContext.Provider
        value={{ isMobileFullscreen: false, setMobileFullscreen: vi.fn() }}
      >
        <ConversaContactsView />
      </MobileViewportContext.Provider>
    );

    const cardsList = await screen.findByTestId("mobile-contacts-list");
    expect(cardsList).toHaveTextContent("Carlos Contato");
    expect(cardsList).toHaveTextContent("Pessoa: Carlos Silva");
    expect(screen.getByRole("button", { name: "Conversar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Editar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Link" })).toBeInTheDocument();

    setViewportWidth(1280);
    rerender(
      <MobileViewportContext.Provider
        value={{ isMobileFullscreen: false, setMobileFullscreen: vi.fn() }}
      >
        <ConversaContactsView />
      </MobileViewportContext.Provider>
    );

    await waitFor(() => {
      expect(screen.queryByTestId("mobile-contacts-list")).not.toBeInTheDocument();
      expect(screen.getByRole("table")).toBeInTheDocument();
    });
  });

  it("aplica fonte 16px mobile, safe-area e alvos de toque confortáveis no ChatComposer", () => {
    render(<ChatComposer entityKey="test-composer" placeholder="Digite..." onSend={vi.fn()} />);
    const textbox = screen.getByPlaceholderText("Digite...");
    expect(textbox.className).toContain("text-base");
    expect(textbox.className).toContain("md:text-sm");
    const sendButton = screen.getByRole("button", { name: "Enviar" });
    expect(sendButton.className).toContain("h-9");
    expect(sendButton.className).toContain("md:h-7");
    expect(textbox.closest("div.border-t")?.className).toContain("pb-safe");
  });
});
