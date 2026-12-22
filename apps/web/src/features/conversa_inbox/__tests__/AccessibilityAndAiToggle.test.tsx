// @vitest-environment jsdom
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaGroupsView } from "@/features/conversa_groups/ConversaGroupsView";
import { ConversaThreadAuditView } from "@/features/conversa_conversas/ConversaThreadAuditView";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { ChatFormattedBody } from "@/features/conversa_inbox/components/ChatFormattedBody";
import {
  CHAT_FONT_SIZE_STORAGE_KEY,
  DEFAULT_CHAT_FONT_SIZE,
  getChatFontSize,
  increaseChatFontSize,
  resetChatFontSize,
} from "@/features/conversa_inbox/chatAccessibility";
import { SLICE_SETTINGS } from "@/features/conversa_inbox/settings";
import type { SliceSettingsRenderContext } from "@/features/settings-registry";
import {
  ShellDrawerHost,
  ShellDrawerProvider,
  useOptionalShellDrawerTrigger,
} from "@/components/ui/shell-drawer-context";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const TestShellDrawerTrigger = () => {
  const drawer = useOptionalShellDrawerTrigger();
  if (!drawer?.showDrawerButton) return null;
  return (
    <button
      type="button"
      data-testid="test-shell-drawer-trigger"
      aria-label={drawer.ariaLabel}
      onClick={drawer.onToggleDrawer}
    >
      Menu
    </button>
  );
};

function renderWithShell(ui: React.ReactElement, pathname: string) {
  return render(
    <ShellDrawerProvider workspaceRole={mockRole} pathname={pathname}>
      <TestShellDrawerTrigger />
      <div data-testid="conversa-page-body">{ui}</div>
      <ShellDrawerHost />
    </ShellDrawerProvider>
  );
}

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
        created_at: "2026-11-23T00:00:00Z",
      },
      isLoading: false,
      login: vi.fn(),
      logout: vi.fn(),
      refreshUser: vi.fn(),
      updateUser: vi.fn(),
    }),
  };
});

let mockRole: "owner" | "admin" | "member" | "viewer" = "owner";

const WORKSPACES_BY_ROLE = {
  owner: {
    id: "ws-acc-1",
    name: "Workspace Acessibilidade",
    slug: "ws-acc",
    owner_id: "u-owner",
    role: "owner" as const,
    created_at: "2026-11-23T00:00:00Z",
  },
  admin: {
    id: "ws-acc-1",
    name: "Workspace Acessibilidade",
    slug: "ws-acc",
    owner_id: "u-owner",
    role: "admin" as const,
    created_at: "2026-11-23T00:00:00Z",
  },
  member: {
    id: "ws-acc-1",
    name: "Workspace Acessibilidade",
    slug: "ws-acc",
    owner_id: "u-owner",
    role: "member" as const,
    created_at: "2026-11-23T00:00:00Z",
  },
  viewer: {
    id: "ws-acc-1",
    name: "Workspace Acessibilidade",
    slug: "ws-acc",
    owner_id: "u-owner",
    role: "viewer" as const,
    created_at: "2026-11-23T00:00:00Z",
  },
};

const STATE_BY_ROLE = {
  owner: { activeWorkspace: WORKSPACES_BY_ROLE.owner, workspaces: [WORKSPACES_BY_ROLE.owner] },
  admin: { activeWorkspace: WORKSPACES_BY_ROLE.admin, workspaces: [WORKSPACES_BY_ROLE.admin] },
  member: { activeWorkspace: WORKSPACES_BY_ROLE.member, workspaces: [WORKSPACES_BY_ROLE.member] },
  viewer: { activeWorkspace: WORKSPACES_BY_ROLE.viewer, workspaces: [WORKSPACES_BY_ROLE.viewer] },
};

const mockNavigate = vi.fn();
const mockRouterState = {
  pathname: "/crm/inbox",
  search: "",
  segments: ["crm", "inbox"],
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => STATE_BY_ROLE[mockRole],
  useOptionalWorkspaces: () => STATE_BY_ROLE[mockRole],
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: mockRouterState.pathname,
    search: mockRouterState.search,
    segments: mockRouterState.segments,
    navigate: mockNavigate,
  }),
}));

describe("Conversa Inbox & Grupos — Acessibilidade (Fonte) no Drawer, Interruptor IA e IA Geral", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    resetChatFontSize();
    mockRole = "owner";
    mockRouterState.pathname = "/crm/inbox";
    mockRouterState.segments = ["crm", "inbox"];
    mockNavigate.mockReset();
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    cleanup();
  });

  function setupMockEndpoints(options?: { aiPaused?: boolean; globalAiEnabled?: boolean }) {
    let threadAiPaused = Boolean(options?.aiPaused);
    let globalAiEnabled = options?.globalAiEnabled ?? true;

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/agent/config")) {
        return { data: { is_enabled: globalAiEnabled } } as never;
      }
      if (url.includes("/conversa/threads/th-1/messages")) {
        return {
          data: [
            {
              id: "msg-1",
              thread_id: "th-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Ana Cliente",
              message_type: "text",
              body: "Olá, gostaria de ajustar o tamanho da leitura.",
              quoted_message_id: "msg-0",
              quoted_sender_name: "Operador",
              quoted_text: "Posso ajudar?",
              status: "read",
              created_at: "2026-11-23T10:00:00Z",
            },
            {
              id: "msg-2",
              thread_id: "th-1",
              direction: "inbound",
              sender_type: "contact",
              sender_name: "Ana Cliente",
              message_type: "audio",
              body: "[audio]",
              media_url: "https://media.example.com/audio.ogg",
              media_mime_type: "audio/ogg",
              transcription_status: "completed",
              transcription_text: "Transcrição acompanhando a fonte do chat.",
              status: "read",
              created_at: "2026-11-23T10:01:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/threads")) {
        return {
          data: [
            {
              id: "th-1",
              code: "CNV-0001",
              workspace_id: "ws-acc-1",
              contact_id: "ct-1",
              contact_name: "Ana Cliente",
              contact_wa_identity: "5531999110001",
              contact_phone: "5531999110001",
              channel: "whatsapp",
              status: "open",
              ai_paused: threadAiPaused,
              unread_count: 0,
              last_message_at: "2026-11-23T10:01:00Z",
              started_at: "2026-11-23T10:00:00Z",
              closed_at: null,
              window_open: true,
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/contacts/ct-1")) {
        return {
          data: {
            id: "ct-1",
            name: "Ana Cliente",
            name_source: "manual",
            phone: "5531999110001",
            wa_identity: "5531999110001",
            channel: "whatsapp",
            ficha: {},
          },
        } as never;
      }
      if (url.includes("/conversa/groups/grp-1/messages")) {
        return {
          data: [
            {
              id: "gmsg-1",
              group_id: "grp-1",
              direction: "inbound",
              sender_type: "participant",
              sender_name: "Carlos Grupo",
              message_type: "text",
              body: "Mensagem no grupo com fonte ajustável.",
              status: "read",
              created_at: "2026-11-23T10:05:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/conversa/groups/grp-1/participants")) {
        return { data: [] } as never;
      }
      if (url.includes("/conversa/groups")) {
        return {
          data: [
            {
              id: "grp-1",
              workspace_id: "ws-acc-1",
              group_jid: "120363000111222@g.us",
              instance_name: "zap-principal",
              subject: "Grupo Suporte",
              participant_count: 3,
              unread_count: 0,
              is_monitored: true,
              last_message_at: "2026-11-23T10:05:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/slices/")) {
        return {
          data: {
            workspace_id: "ws-acc-1",
            slice_id: "conversa_inbox",
            is_enabled: true,
            audit_mutations: true,
            emit_webhooks: true,
            custom_params: {},
            role_permissions: [],
          },
        } as never;
      }
      return { data: [] } as never;
    });

    const patchSpy = vi
      .spyOn(AXIOS_INSTANCE, "patch")
      .mockImplementation(async (_url: string, body?: unknown) => {
        const payload = body as { ai_paused?: boolean } | undefined;
        if (typeof payload?.ai_paused === "boolean") {
          threadAiPaused = payload.ai_paused;
        }
        return { data: { id: "th-1", ai_paused: threadAiPaused } } as never;
      });

    const putSpy = vi
      .spyOn(AXIOS_INSTANCE, "put")
      .mockImplementation(async (_url: string, body?: unknown) => {
        const payload = body as { is_enabled?: boolean } | undefined;
        if (typeof payload?.is_enabled === "boolean") {
          globalAiEnabled = payload.is_enabled;
        }
        return { data: { is_enabled: globalAiEnabled } } as never;
      });

    return { getSpy, patchSpy, putSpy };
  }

  it("permite membro/viewer abrir o Drawer apenas com Acessibilidade, ajusta fonte (11px-20px + restaurar) em localStorage e compartilha entre Inbox e Grupos", async () => {
    mockRole = "member";
    const { getSpy } = setupMockEndpoints();
    const user = userEvent.setup();

    const { unmount } = renderWithShell(<ConversaInboxView />, "/crm/inbox");

    await screen.findByText("Olá, gostaria de ajustar o tamanho da leitura.");

    const timelineContainer = document.querySelector("[data-chat-font-size]") as HTMLElement;
    expect(timelineContainer).toHaveAttribute("data-chat-font-size", String(DEFAULT_CHAT_FONT_SIZE));
    expect(timelineContainer.style.getPropertyValue("--sf-chat-font-size")).toBe("13px");

    expect(
      within(screen.getByTestId("conversa-page-body")).queryByRole("button", {
        name: "Acessibilidade e Configurações da Caixa de Entrada",
      })
    ).toBeNull();
    const gearBtn = screen.getByRole("button", {
      name: "Acessibilidade e Configurações da Caixa de Entrada",
    });
    await user.click(gearBtn);

    const drawer = await screen.findByRole("dialog", {
      name: "Painel de Operações de Caixa de Entrada",
    });

    // Não-owner vê Acessibilidade, mas não vê IA Geral, Cadastros Auxiliares nem Links
    expect(within(drawer).getByTestId("drawer-accessibility-section")).toBeInTheDocument();
    expect(within(drawer).queryByTestId("drawer-global-ai-section")).toBeNull();
    expect(within(drawer).queryByText("Cadastros Auxiliares")).toBeNull();
    expect(within(drawer).queryByText("Links & Módulos Relacionados")).toBeNull();
    expect(getSpy).not.toHaveBeenCalledWith(expect.stringContaining("/slices/conversa_inbox/settings"));

    const decBtn = within(drawer).getByTestId("chat-font-decrease-btn");
    const incBtn = within(drawer).getByTestId("chat-font-increase-btn");
    const resetBtn = within(drawer).getByTestId("chat-font-reset-btn");
    const sizeVal = within(drawer).getByTestId("chat-font-size-value");

    expect(sizeVal).toHaveTextContent("13px");
    expect(resetBtn).toBeDisabled();

    // Aumenta até 15px e valida persistência + CSS var na timeline
    await user.click(incBtn);
    await user.click(incBtn);
    expect(sizeVal).toHaveTextContent("15px");
    expect(resetBtn).toBeEnabled();
    expect(window.localStorage.getItem(CHAT_FONT_SIZE_STORAGE_KEY)).toBe("15");
    expect(timelineContainer).toHaveAttribute("data-chat-font-size", "15");
    expect(timelineContainer.style.getPropertyValue("--sf-chat-font-size")).toBe("15px");

    // Diminui até o mínimo (11px) e valida trava
    for (let i = 0; i < 6; i += 1) {
      await user.click(decBtn);
    }
    expect(sizeVal).toHaveTextContent("11px");
    expect(decBtn).toBeDisabled();

    // Restaura padrão (13px) e depois ajusta para 18px para verificar em Grupos
    await user.click(resetBtn);
    expect(sizeVal).toHaveTextContent("13px");
    expect(resetBtn).toBeDisabled();

    for (let i = 0; i < 5; i += 1) {
      await user.click(incBtn);
    }
    expect(sizeVal).toHaveTextContent("18px");

    unmount();

    // Abre /crm/grupos como viewer e confirma que herdou 18px e abre o Drawer com Acessibilidade
    mockRole = "viewer";
    mockRouterState.pathname = "/crm/grupos";
    mockRouterState.segments = ["crm", "grupos"];

    renderWithShell(<ConversaGroupsView />, "/crm/grupos");
    await screen.findByText("Mensagem no grupo com fonte ajustável.");

    const groupTimeline = document.querySelector("[data-chat-font-size]") as HTMLElement;
    expect(groupTimeline).toHaveAttribute("data-chat-font-size", "18");
    expect(groupTimeline.style.getPropertyValue("--sf-chat-font-size")).toBe("18px");

    await user.click(
      screen.getByRole("button", { name: "Acessibilidade e Configurações de Grupos" })
    );
    const groupDrawer = await screen.findByRole("dialog", {
      name: "Painel de Operações de Grupos de WhatsApp",
    });
    expect(within(groupDrawer).getByTestId("chat-font-size-value")).toHaveTextContent("18px");
  });

  it("substitui 'Pausar IA' pelo interruptor 'IA' por conversa e sincroniza com a chave mestre 'IA Geral' no Drawer", async () => {
    mockRole = "owner";
    const { patchSpy, putSpy } = setupMockEndpoints({ aiPaused: false, globalAiEnabled: true });
    const user = userEvent.setup();

    renderWithShell(<ConversaInboxView />, "/crm/inbox");

    await screen.findByText("Olá, gostaria de ajustar o tamanho da leitura.");

    // Cabeçalho mostra 'IA' ligado (e nunca 'Pausar IA')
    expect(screen.queryByText("Pausar IA")).toBeNull();
    const headerToggleWrap = screen.getByTestId("inbox-thread-ai-toggle");
    expect(headerToggleWrap).toHaveTextContent("IA");
    const threadAiSwitch = within(headerToggleWrap).getByRole("switch");
    expect(threadAiSwitch).toHaveAttribute("aria-checked", "true");
    expect(threadAiSwitch).toBeEnabled();

    // Desliga IA apenas nesta conversa -> envia ai_paused: true e exibe 'IA desligada' na lista
    await user.click(threadAiSwitch);
    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-acc-1/conversa/threads/th-1",
        { ai_paused: true }
      );
    });
    expect(threadAiSwitch).toHaveAttribute("aria-checked", "false");
    expect(await screen.findByText("IA desligada")).toBeInTheDocument();

    // Abre Drawer como owner e valida IA Geral + Cadastros Auxiliares + Links
    await user.click(
      screen.getByRole("button", { name: "Painel de Operações da Caixa de Entrada" })
    );
    const drawer = await screen.findByRole("dialog", {
      name: "Painel de Operações de Caixa de Entrada",
    });
    expect(within(drawer).getByTestId("drawer-accessibility-section")).toBeInTheDocument();
    expect(within(drawer).getByTestId("drawer-global-ai-section")).toBeInTheDocument();
    expect(within(drawer).getByText("Cadastros Auxiliares")).toBeInTheDocument();
    expect(within(drawer).getByText("Links & Módulos Relacionados")).toBeInTheDocument();

    // Religa IA na conversa para validar bloqueio pela chave mestre
    await user.click(within(drawer).getByRole("button", { name: "Fechar Painel" }));
    await user.click(threadAiSwitch);
    await waitFor(() => {
      expect(patchSpy).toHaveBeenLastCalledWith(
        "/api/v1/workspaces/ws-acc-1/conversa/threads/th-1",
        { ai_paused: false }
      );
    });
    expect(threadAiSwitch).toHaveAttribute("aria-checked", "true");
    expect(screen.queryByText("IA desligada")).toBeNull();

    // Desliga IA Geral no Drawer -> trava e desliga visualmente o interruptor da conversa
    await user.click(
      screen.getByRole("button", { name: "Painel de Operações da Caixa de Entrada" })
    );
    const reopenedDrawer = await screen.findByRole("dialog", {
      name: "Painel de Operações de Caixa de Entrada",
    });
    const globalAiSwitch = within(reopenedDrawer).getByRole("switch", {
      name: "Alternar IA Geral na Caixa de Entrada",
    });
    expect(globalAiSwitch).toHaveAttribute("aria-checked", "true");

    await user.click(globalAiSwitch);
    await waitFor(() => {
      expect(putSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-acc-1/conversa/agent/config",
        { is_enabled: false }
      );
    });
    expect(globalAiSwitch).toHaveAttribute("aria-checked", "false");
    expect(threadAiSwitch).toHaveAttribute("aria-checked", "false");
    expect(threadAiSwitch).toBeDisabled();
    expect(screen.queryByText("IA desligada")).toBeNull();

    // Religa IA Geral -> interruptor individual volta ativo preservando preferência (ligado)
    await user.click(globalAiSwitch);
    await waitFor(() => {
      expect(putSpy).toHaveBeenLastCalledWith(
        "/api/v1/workspaces/ws-acc-1/conversa/agent/config",
        { is_enabled: true }
      );
    });
    expect(threadAiSwitch).toBeEnabled();
    expect(threadAiSwitch).toHaveAttribute("aria-checked", "true");
  });

  it("preserva tamanho de fonte em memória quando localStorage.setItem falha e evita leituras repetidas em getChatFontSize", () => {
    const getItemSpy = vi.spyOn(Storage.prototype, "getItem");
    const setItemSpy = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("QuotaExceededError", "QuotaExceededError");
    });

    const before = getChatFontSize();
    expect(getItemSpy).not.toHaveBeenCalled();

    const increased = increaseChatFontSize();
    expect(increased).toBe(before + 1);
    expect(setItemSpy).toHaveBeenCalled();
    expect(getChatFontSize()).toBe(before + 1);
    expect(getItemSpy).not.toHaveBeenCalled();
  });

  it("remove text-xs fixo do wrapper de bloco de código em ChatFormattedBody preservando escala em --sf-chat-font-size", () => {
    const { container } = render(
      <ChatFormattedBody text={"```ts\nconst ok = true;\n```"} />
    );
    const codePre = container.querySelector("pre");
    expect(codePre).not.toBeNull();
    expect(codePre?.className).toContain("text-[0.92em]");
    const wrapper = codePre?.parentElement;
    expect(wrapper?.className).not.toContain("text-xs");
  });

  it("trava switch IA Geral durante loading inicial e exibe alerta se GET /conversa/agent/config falhar", async () => {
    let rejectCfg!: (err: Error) => void;
    const pendingPromise = new Promise<never>((_resolve, reject) => {
      rejectCfg = reject;
    });
    vi.spyOn(AXIOS_INSTANCE, "get").mockReturnValueOnce(pendingPromise as never);

    const globalSectionDef = SLICE_SETTINGS.find(
      (s) => s.sliceIds?.includes("conversa_inbox") && !s.sliceIds?.includes("conversa_groups")
    );
    expect(globalSectionDef?.renderTopBlocks).toBeDefined();

    const mockSettingsCtx: SliceSettingsRenderContext = {
      workspaceId: "ws-acc-1",
      sliceId: "conversa_inbox",
      sliceLabel: "Caixa de Entrada",
      sliceSlug: "conversa_inbox",
      workspaceName: "Workspace Acessibilidade",
      workspaceSlug: "ws-acc",
      userRole: "owner",
      customParams: {},
      setCustomParams: vi.fn(),
      saving: false,
      activeCustomModalKey: null,
      openCustomModal: vi.fn(),
      closeModal: vi.fn(),
      openParametersModal: vi.fn(),
      closeDrawer: vi.fn(),
      navigate: vi.fn(),
      persistSettingsAndCloseModal: vi.fn().mockResolvedValue(undefined),
      copyToClipboard: vi.fn().mockResolvedValue(undefined),
    };

    render(<>{globalSectionDef!.renderTopBlocks!(mockSettingsCtx)}</>);

    const sw = screen.getByRole("switch", { name: "Alternar IA Geral na Caixa de Entrada" });
    expect(sw).toBeDisabled();

    rejectCfg(new Error("Network error"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Não foi possível carregar a configuração de IA Geral/i
    );
    expect(sw).toBeEnabled();
  });

  it("desabilita interruptor IA para papel viewer e executa rollback em falhas de PATCH e PUT", async () => {
    mockRole = "viewer";
    const { patchSpy, putSpy } = setupMockEndpoints({ aiPaused: false, globalAiEnabled: true });
    const user = userEvent.setup();

    renderWithShell(<ConversaInboxView />, "/crm/inbox");
    await screen.findByText("Olá, gostaria de ajustar o tamanho da leitura.");

    const viewerToggle = screen.getByTestId("inbox-thread-ai-toggle");
    const viewerSwitch = within(viewerToggle).getByRole("switch");
    expect(viewerSwitch).toBeDisabled();
    await user.click(viewerSwitch);
    expect(patchSpy).not.toHaveBeenCalled();

    cleanup();
    mockRole = "owner";
    patchSpy.mockRejectedValueOnce(new Error("500 patch fail"));
    putSpy.mockRejectedValueOnce(new Error("500 put fail"));

    renderWithShell(<ConversaInboxView />, "/crm/inbox");
    await screen.findByText("Olá, gostaria de ajustar o tamanho da leitura.");
    const ownerSwitch = within(screen.getByTestId("inbox-thread-ai-toggle")).getByRole("switch");
    expect(ownerSwitch).toHaveAttribute("aria-checked", "true");

    await user.click(ownerSwitch);
    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalled();
    });
    await waitFor(() => {
      expect(ownerSwitch).toHaveAttribute("aria-checked", "true");
    });

    await user.click(
      screen.getByRole("button", { name: "Painel de Operações da Caixa de Entrada" })
    );
    const drawer = await screen.findByRole("dialog", {
      name: "Painel de Operações de Caixa de Entrada",
    });
    const globalSwitch = within(drawer).getByRole("switch", {
      name: "Alternar IA Geral na Caixa de Entrada",
    });
    await user.click(globalSwitch);
    await waitFor(() => {
      expect(putSpy).toHaveBeenCalled();
    });
    expect(await within(drawer).findByRole("alert")).toHaveTextContent(
      /Não foi possível atualizar a configuração de IA Geral/i
    );
    expect(globalSwitch).toHaveAttribute("aria-checked", "true");
    expect(ownerSwitch).toHaveAttribute("aria-checked", "true");
  });

  it("reflete 'IA desligada (IA Geral)' na auditoria de conversa quando agent/config está desativado", async () => {
    mockRole = "owner";
    mockRouterState.pathname = "/crm/conversas/CNV-0001";
    mockRouterState.segments = ["crm", "conversas", "CNV-0001"];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/agent/config")) {
        return { data: { is_enabled: false } } as never;
      }
      if (url.includes("/conversa/threads/by-ref/CNV-0001")) {
        return {
          data: {
            id: "th-1",
            code: "CNV-0001",
            workspace_id: "ws-acc-1",
            contact_id: "ct-1",
            contact_name: "Ana Cliente",
            contact_wa_identity: "5531999110001",
            contact_phone: "5531999110001",
            channel: "whatsapp",
            status: "open",
            ai_paused: false,
            unread_count: 0,
            window_open: true,
            is_test: false,
            started_at: "2026-11-23T10:00:00Z",
            closed_at: null,
            messages_count: 1,
          },
        } as never;
      }
      if (url.includes("/conversa/threads/th-1/messages")) {
        return { data: [] } as never;
      }
      return { data: [] } as never;
    });

    render(<ConversaThreadAuditView />);

    expect(await screen.findByText("IA desligada (IA Geral)")).toBeInTheDocument();
  });

  it("exibe interruptor Carimbo do Nome em conversa_groups para owner/admin, alterna via PUT /agent/config e faz rollback em erro", async () => {
    const groupsContrib = SLICE_SETTINGS.find(
      (c) => c.sliceIds?.includes("conversa_groups") && c.sliceIds?.length === 1
    );
    expect(groupsContrib).toBeDefined();

    // Member não vê a seção
    const memberCtx: SliceSettingsRenderContext = {
      workspaceId: "ws-acc-1",
      sliceId: "conversa_groups",
      sliceLabel: "Grupos",
      sliceSlug: "grupos",
      workspaceName: "Workspace Acessibilidade",
      workspaceSlug: "ws-acc",
      userRole: "member",
      customParams: {},
      setCustomParams: vi.fn(),
      saving: false,
      activeCustomModalKey: null,
      openCustomModal: vi.fn(),
      closeModal: vi.fn(),
      openParametersModal: vi.fn(),
      closeDrawer: vi.fn(),
      navigate: vi.fn(),
      persistSettingsAndCloseModal: vi.fn().mockResolvedValue(undefined),
      copyToClipboard: vi.fn().mockResolvedValue(undefined),
    };
    expect(groupsContrib?.renderTopBlocks?.(memberCtx)).toBeNull();

    // Owner vê, carrega estado e alterna com rollback em erro
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: { group_sender_stamp_enabled: true },
    } as never);
    const putSpy = vi
      .spyOn(AXIOS_INSTANCE, "put")
      .mockResolvedValueOnce({ data: { group_sender_stamp_enabled: false } } as never)
      .mockRejectedValueOnce(new Error("500 fail"));

    const ownerCtx: SliceSettingsRenderContext = {
      ...memberCtx,
      userRole: "owner",
    };
    const user = userEvent.setup();
    render(<>{groupsContrib?.renderTopBlocks?.(ownerCtx)}</>);

    const section = await screen.findByTestId("drawer-group-sender-stamp-section");
    expect(section).toHaveTextContent("Carimbo do Nome");
    const stampSwitch = within(section).getByRole("switch", {
      name: "Alternar Carimbo do Nome nos Grupos",
    });
    await waitFor(() => expect(stampSwitch).not.toBeDisabled());
    expect(stampSwitch).toHaveAttribute("aria-checked", "true");

    await user.click(stampSwitch);
    await waitFor(() => {
      expect(putSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-acc-1/conversa/agent/config",
        { group_sender_stamp_enabled: false }
      );
    });
    expect(stampSwitch).toHaveAttribute("aria-checked", "false");

    await user.click(stampSwitch);
    expect(await within(section).findByRole("alert")).toHaveTextContent(
      /Não foi possível atualizar a configuração de Carimbo do Nome/i
    );
    expect(stampSwitch).toHaveAttribute("aria-checked", "false");
  });
});
