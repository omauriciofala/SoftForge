import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AvatarLightboxModal } from "@/components/ui/avatar-lightbox-modal";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-conversa-1",
  name: "Workspace Conversa",
  slug: "ws-conversa",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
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
    navigate: vi.fn(),
  }),
}));

describe("Drawer Ficha Estilo WhatsApp Web + Avatar Lightbox HD", () => {
  beforeEach(() => {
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
});
