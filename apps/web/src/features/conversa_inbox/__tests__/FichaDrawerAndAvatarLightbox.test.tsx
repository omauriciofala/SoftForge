import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AvatarLightboxModal } from "@/components/ui/avatar-lightbox-modal";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

let currentMockRole: "owner" | "admin" | "member" | "viewer" = "owner";

const mockWsOwner = {
  id: "ws-conversa-1",
  name: "Workspace Conversa",
  slug: "ws-conversa",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
};

const mockWsViewer = {
  ...mockWsOwner,
  role: "viewer" as const,
};

const mockWorkspacesOwner = [mockWsOwner];
const mockWorkspacesViewer = [mockWsViewer];
const mockWs = mockWsOwner;

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: currentMockRole === "viewer" ? mockWsViewer : mockWsOwner,
    workspaces: currentMockRole === "viewer" ? mockWorkspacesViewer : mockWorkspacesOwner,
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: currentMockRole === "viewer" ? mockWsViewer : mockWsOwner,
    workspaces: currentMockRole === "viewer" ? mockWorkspacesViewer : mockWorkspacesOwner,
  }),
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/crm/inbox",
    search: "",
    navigate: vi.fn(),
  }),
}));

describe("Drawer Ficha Estilo WhatsApp Web + Avatar Lightbox HD", () => {
  beforeEach(() => {
    currentMockRole = "owner";
    vi.restoreAllMocks();
  });

  it("inicia a Caixa de Entrada com o drawer Ficha fechado, abre ao clicar no avatar/nome na barra superior, habilita o Lightbox ao carregar a foto HD e mantém o zoom ao alternar A -> B -> A", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-1",
              workspace_id: mockWs.id,
              contact_id: "ct-1",
              contact_name: "Maria Representações",
              contact_wa_identity: "559990107004@s.whatsapp.net",
              contact_phone: "559990107004",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: "2026-11-17T10:00:00Z",
              closed_at: null,
            },
            {
              id: "th-2",
              workspace_id: mockWs.id,
              contact_id: "ct-2",
              contact_name: "João Distribuidora",
              contact_wa_identity: "559990107005@s.whatsapp.net",
              contact_phone: "559990107005",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: "2026-11-17T10:05:00Z",
              closed_at: null,
            },
          ],
        };
      }
      if (url.includes("/conversa/contacts")) {
        return {
          data: [
            {
              id: "ct-1",
              name: "Maria Representações",
              name_source: "whatsapp_pushname",
              phone: "559990107004",
              wa_identity: "559990107004@s.whatsapp.net",
              channel: "whatsapp",
              ficha: { cidade: "Imperatriz" },
            },
            {
              id: "ct-2",
              name: "João Distribuidora",
              name_source: "whatsapp_pushname",
              phone: "559990107005",
              wa_identity: "559990107005@s.whatsapp.net",
              channel: "whatsapp",
              ficha: { cidade: "Açailândia" },
            },
          ],
        };
      }
      return { data: [] };
    });

    render(<ConversaInboxView />);

    const openHeaderBtn = await screen.findByRole("button", {
      name: "Abrir Ficha de Maria Representações",
    });

    // Inicia fechado por padrão (como no WhatsApp Web)
    expect(screen.queryByLabelText("Ficha de Qualificação do Contato")).toBeNull();

    // Clica no avatar/nome na barra superior da conversa -> abre o drawer Ficha
    await user.click(openHeaderBtn);

    const drawer = await screen.findByLabelText("Ficha de Qualificação do Contato");
    expect(drawer).toBeTruthy();

    // Antes de carregar imagem real (somente iniciais), o botão de zoom permanece desabilitado
    const avatarHeroBtn = screen.getByRole("button", {
      name: "Avatar de Maria Representações",
    });
    expect(avatarHeroBtn).toHaveProperty("disabled", true);
    expect(avatarHeroBtn.querySelector(".h-24.w-24")).toBeTruthy();
    expect(avatarHeroBtn.querySelector(".h-32.w-32")).toBeNull();

    // Simula carregamento da foto HD (?full=1) dentro do drawer para Contato A
    const imgsA = drawer.querySelectorAll("img");
    expect(imgsA.length).toBe(1);
    expect(imgsA[0].getAttribute("src")).toContain("full=1");

    Object.defineProperty(imgsA[0], "naturalWidth", { value: 640, configurable: true });
    fireEvent.load(imgsA[0]);

    const zoomEnabledBtn = await screen.findByRole("button", {
      name: "Ampliar foto de perfil de Maria Representações",
    });
    expect(zoomEnabledBtn).toHaveProperty("disabled", false);

    // Alterna para Contato B com o drawer aberto e volta para Contato A (regressão de useEffect A -> B -> A)
    const btnThreadB = screen.getByText("João Distribuidora").closest("button");
    expect(btnThreadB).toBeTruthy();
    await user.click(btnThreadB!);

    await screen.findByRole("button", { name: "Avatar de João Distribuidora" });

    const btnThreadA = screen.getAllByText("Maria Representações")[0].closest("button");
    expect(btnThreadA).toBeTruthy();
    await user.click(btnThreadA!);

    // Como Maria já carregou a foto em loadedAvatarTargets, o zoom continua habilitado imediatamente!
    const zoomEnabledAgain = await screen.findByRole("button", {
      name: "Ampliar foto de perfil de Maria Representações",
    });
    expect(zoomEnabledAgain).toHaveProperty("disabled", false);

    // Clicar no avatar no drawer abre o Lightbox ampliado
    await user.click(zoomEnabledAgain);

    const lightbox = await screen.findByRole("dialog", {
      name: "Foto de perfil de Maria Representações",
    });
    expect(lightbox).toBeTruthy();
    expect(screen.getByText("100%")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Aumentar zoom" }));
    expect(screen.getByText("150%")).toBeTruthy();

    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(
        screen.queryByRole("dialog", {
          name: "Foto de perfil de Maria Representações",
        })
      ).toBeNull();
    });
  });

  it("inicia Grupos de WhatsApp com a Ficha do Grupo fechada e abre ao clicar no avatar/título do grupo na barra superior", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/groups") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "11111111-2222-3333-4444-555555555555",
              workspace_id: mockWs.id,
              group_jid: "120363049999@g.us",
              instance_name: "M&M Representações",
              subject: "Equipe Comercial Sul",
              description: "Grupo oficial de pedidos",
              participant_count: 18,
              is_monitored: true,
              unread_count: 0,
              last_message_at: "2026-11-17T10:30:00Z",
              last_message_preview: "Bom dia equipe",
            },
          ],
        };
      }
      return { data: [] };
    });

    render(<ConversaGroupsView />);

    const openGroupFichaBtn = await screen.findByRole("button", {
      name: "Abrir Ficha do grupo Equipe Comercial Sul",
    });

    expect(screen.queryByLabelText("Ficha do Grupo")).toBeNull();

    await user.click(openGroupFichaBtn);

    const groupDrawer = await screen.findByLabelText("Ficha do Grupo");
    expect(groupDrawer).toBeTruthy();
    expect(screen.getByText("Grupo oficial de pedidos")).toBeTruthy();
    const groupAvatarBtn = screen.getByRole("button", {
      name: "Avatar do grupo Equipe Comercial Sul",
    });
    expect(groupAvatarBtn.querySelector(".h-24.w-24")).toBeTruthy();
    expect(groupAvatarBtn.querySelector(".h-32.w-32")).toBeNull();
  });

  it("permite clique de zoom sem triplo toggle e fallback automático de imagem no AvatarLightboxModal", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    render(
      <AvatarLightboxModal
        open
        src="/api/v1/whatsapp/avatars/ws-1?target=559990107004&full=1"
        fallbackSrc="/api/v1/whatsapp/avatars/ws-1?target=559990107004"
        title="Contato Teste"
        subtitle="559990107004"
        onClose={onClose}
      />
    );

    const dialog = await screen.findByRole("dialog", {
      name: "Foto de perfil de Contato Teste",
    });
    const mainImg = dialog.querySelectorAll("img")[1];
    expect(mainImg.getAttribute("src")).toContain("full=1");

    // Se a URL full falhar, cai automaticamente no fallbackSrc
    fireEvent.error(mainImg);
    expect(mainImg.getAttribute("src")).toBe(
      "/api/v1/whatsapp/avatars/ws-1?target=559990107004"
    );

    await user.click(mainImg);
    expect(screen.getByText("200%")).toBeTruthy();
  });

  it("exibe sempre Cidade em Campos Qualificados, carrega municípios da BrasilAPI por UF/DDD, salva via PATCH e bloqueia edição para viewer", async () => {
    const user = userEvent.setup();
    let contactFicha: Record<string, unknown> = { ddd: "99" };

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-city-1",
              workspace_id: mockWs.id,
              contact_id: "ct-city-1",
              contact_name: "Carlos Sem Cidade",
              contact_wa_identity: "5599991234567@s.whatsapp.net",
              contact_phone: "5599991234567",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: "2026-11-17T10:00:00Z",
              closed_at: null,
            },
          ],
        };
      }
      if (url.includes("/conversa/contacts/ct-city-1")) {
        return {
          data: {
            id: "ct-city-1",
            name: "Carlos Sem Cidade",
            name_source: "manual",
            phone: "5599991234567",
            wa_identity: "5599991234567@s.whatsapp.net",
            channel: "whatsapp",
            ficha: contactFicha,
          },
        };
      }
      if (url.includes("/brasilapi/ibge/municipios/MA")) {
        return {
          data: [
            { nome: "Imperatriz", codigo_ibge: "2105302" },
            { nome: "Açailândia", codigo_ibge: "2100055" },
          ],
        };
      }
      if (url.includes("/brasilapi/ibge/municipios/PA")) {
        return {
          data: [
            { nome: "Parauapebas", codigo_ibge: "1505536" },
            { nome: "Marabá", codigo_ibge: "1504208" },
          ],
        };
      }
      return { data: [] };
    });

    const patchSpy = vi
      .spyOn(AXIOS_INSTANCE, "patch")
      .mockImplementation(async (_url: string, body: any) => {
        contactFicha = body.ficha;
        return {
          data: {
            id: "ct-city-1",
            name: "Carlos Sem Cidade",
            name_source: "manual",
            phone: "5599991234567",
            wa_identity: "5599991234567@s.whatsapp.net",
            channel: "whatsapp",
            ficha: contactFicha,
          },
        };
      });

    const { unmount } = render(<ConversaInboxView />);

    await user.click(
      await screen.findByRole("button", { name: "Abrir Ficha de Carlos Sem Cidade" })
    );

    const section = await screen.findByTestId("contact-ficha-qualified-section");
    expect(within(section).getByText("Campos Qualificados")).toBeTruthy();
    const cityRow = within(section).getByTestId("ficha-city-row");
    expect(cityRow.textContent).toContain("Não informada");

    await user.click(within(cityRow).getByTestId("edit-ficha-city-btn"));

    // UF inicial deve vir do DDD 99 -> MA
    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith(
        "/api/v1/brasilapi/ibge/municipios/MA"
      );
    });

    // Troca UF para PA -> Pará e seleciona Parauapebas
    const ufWrapper = screen.getByTestId("city-uf-select");
    await user.click(within(ufWrapper).getByRole("combobox"));
    await user.click(within(ufWrapper).getByRole("button", { name: /PA — Pará/i }));

    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith(
        "/api/v1/brasilapi/ibge/municipios/PA"
      );
    });

    const municipioWrapper = screen.getByTestId("city-municipio-select");
    await user.click(within(municipioWrapper).getByRole("combobox"));
    await user.click(await within(municipioWrapper).findByRole("button", { name: /Parauapebas/i }));

    await user.click(within(screen.getByTestId("ficha-city-row")).getByRole("button", { name: /^Salvar$/i }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/contacts/ct-city-1`,
        {
          ficha: {
            ddd: "99",
            cidade: "Parauapebas",
            uf: "PA",
            estado: "Pará",
          },
        }
      );
    });

    expect((await screen.findByTestId("ficha-city-row")).textContent).toContain("Parauapebas - PA");
    unmount();

    // Papel viewer: Campos Qualificados exibe Cidade somente leitura (sem botão de edição)
    currentMockRole = "viewer";
    render(<ConversaInboxView />);
    await user.click(
      await screen.findByRole("button", { name: "Abrir Ficha de Carlos Sem Cidade" })
    );
    const viewerCityRow = await screen.findByTestId("ficha-city-row");
    expect(viewerCityRow.textContent).toContain("Parauapebas - PA");
    expect(within(viewerCityRow).queryByTestId("edit-ficha-city-btn")).toBeNull();
  });
});
