import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { SliceSettingsDrawer } from "@/components/ui/slice-settings-drawer";
import { ChatMessageComposer } from "@/features/conversa_inbox/components/ChatMessageComposer";
import { MessageTemplatesManagerModal } from "@/features/conversa_inbox/components/MessageTemplatesManagerModal";
import {
  type ConversaMessageTemplate,
  extractCleanContactNames,
  renderMessageTemplate,
} from "@/features/conversa_inbox/conversaMessageTemplatesApi";
import { ConversaContactEditModal } from "@/features/conversa_contacts/components/ConversaContactEditModal";
import { AutoCadastroInviteModal } from "@/features/pessoas_todas/components/AutoCadastroInviteModal";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockNavigate = vi.fn();

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/crm/inbox",
    segments: ["crm", "inbox"],
    navigate: mockNavigate,
  }),
}));

const mockWorkspace = {
  id: "ws-tpl-1",
  name: "RedePronta Telecom",
  slug: "redepronta",
  owner_id: "u-owner-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWorkspace,
    workspaces: [mockWorkspace],
  }),
}));

const mockAuthState = {
  user: {
    id: "u-owner-1",
    email: "ana@redepronta.com",
    full_name: "Ana Operadora",
    is_active: true,
    is_superuser: false,
    created_at: "2026-11-01T00:00:00Z",
  },
  isLoading: false,
  login: vi.fn(),
  logout: vi.fn(),
  refreshUser: vi.fn(),
  updateUser: vi.fn(),
};

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => mockAuthState,
  useOptionalAuth: () => mockAuthState,
}));

const SAMPLE_SYSTEM_TEMPLATE: ConversaMessageTemplate = {
  id: "tpl-sys-1",
  workspace_id: "ws-tpl-1",
  key: "auto_cadastro_link",
  title: "Link de Auto-Cadastro",
  description: "Mensagem enviada ao compartilhar o link seguro de auto-cadastro (/c/...).",
  category: "system",
  shortcut: null,
  body: "Olá! Para completar ou atualizar seu cadastro, acesse o link: {{link}}",
  default_body: "Olá! Para completar ou atualizar seu cadastro, acesse o link: {{link}}",
  required_variables: ["link"],
  available_variables: [
    "link",
    "nome_contato",
    "primeiro_nome",
    "validade",
    "empresa",
    "atendente",
  ],
  is_system: true,
  is_active: true,
  sort_order: 0,
  created_at: "2026-12-01T00:00:00Z",
  updated_at: "2026-12-01T00:00:00Z",
};

const SAMPLE_CUSTOM_TEMPLATE: ConversaMessageTemplate = {
  id: "tpl-cust-1",
  workspace_id: "ws-tpl-1",
  key: "saudacao",
  title: "Saudação inicial",
  description: null,
  category: "custom",
  shortcut: "ola",
  body: "Olá *{{primeiro_nome}}*! Aqui é {{atendente}} da {{empresa}}.",
  default_body: null,
  required_variables: [],
  available_variables: ["nome_contato", "primeiro_nome", "empresa", "atendente"],
  is_system: false,
  is_active: true,
  sort_order: 1,
  created_at: "2026-12-01T00:00:00Z",
  updated_at: "2026-12-01T00:00:00Z",
};

describe("7YK-MN8 — Templates de Mensagens no CRM Conversa", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: vi.fn().mockResolvedValue(undefined) },
      configurable: true,
    });
  });

  it("renderiza variáveis de template corretamente e limpa nome quando for telefone/placeholder", () => {
    const cleanPhone = extractCleanContactNames("5531999998888@s.whatsapp.net");
    expect(cleanPhone).toEqual({ fullName: "", firstName: "" });

    const renderedNoName = renderMessageTemplate(
      "Olá {{primeiro_nome}}! Acesse ({{validade}}): {{link}}",
      {
        link: "https://softforge.redepronta.com/c/8eXTWeKN9I",
        nome_contato: cleanPhone.fullName,
        primeiro_nome: cleanPhone.firstName,
        validade: "24 horas",
      }
    );
    expect(renderedNoName).toBe(
      "Olá! Acesse (24 horas): https://softforge.redepronta.com/c/8eXTWeKN9I"
    );

    const renderedWithName = renderMessageTemplate(
      "Olá *{{primeiro_nome}}* ({{nome_contato}}), bem-vindo à {{empresa}}!",
      {
        nome_contato: "Carlos Eduardo",
        empresa: "RedePronta Telecom",
      }
    );
    expect(renderedWithName).toBe(
      "Olá *Carlos* (Carlos Eduardo), bem-vindo à RedePronta Telecom!"
    );
  });

  it("exibe o card Templates de Mensagens em Cadastros Auxiliares de inbox, grupos e contatos sem Respostas Rápidas", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/slices/")) {
        return {
          data: {
            is_enabled: true,
            audit_mutations: true,
            emit_webhooks: true,
            custom_params: {},
            role_permissions: [],
          },
        } as never;
      }
      if (url.includes("/conversa/message-templates")) {
        return { data: [SAMPLE_SYSTEM_TEMPLATE, SAMPLE_CUSTOM_TEMPLATE] } as never;
      }
      return { data: {} } as never;
    });

    const user = userEvent.setup();

    for (const slice of [
      { id: "conversa_inbox", label: "Caixa de Entrada", slug: "crm/inbox" },
      { id: "conversa_groups", label: "Grupos", slug: "crm/grupos" },
      { id: "conversa_contacts", label: "Contatos", slug: "crm/contatos" },
    ]) {
      const { unmount } = render(
        <SliceSettingsDrawer
          open={true}
          onClose={vi.fn()}
          sliceId={slice.id}
          sliceLabel={slice.label}
          sliceSlug={slice.slug}
        />
      );

      const cardBtn = await screen.findByTestId("drawer-open-message-templates-btn");
      expect(cardBtn).toHaveTextContent("Templates de Mensagens");
      expect(screen.queryByText(/Respostas Rápidas \(Atalhos\)/i)).toBeNull();

      if (slice.id === "conversa_inbox") {
        await user.click(cardBtn);
        expect(
          await screen.findByTestId("message-templates-manager-modal")
        ).toBeInTheDocument();
      }
      unmount();
    }
  });

  it("edita template de sistema com toolbar WhatsApp, chips de variáveis, validação de {{link}}, Restaurar padrão e CRUD customizado", async () => {
    const store: ConversaMessageTemplate[] = [
      { ...SAMPLE_SYSTEM_TEMPLATE },
      { ...SAMPLE_CUSTOM_TEMPLATE },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async () => ({
      data: store.map((i) => ({ ...i })),
    }) as never);

    const patchSpy = vi
      .spyOn(AXIOS_INSTANCE, "patch")
      .mockImplementation(async (url: string, body: unknown) => {
        const id = url.split("/").pop()!;
        const idx = store.findIndex((t) => t.id === id);
        const payload = body as Partial<ConversaMessageTemplate>;
        store[idx] = { ...store[idx], ...payload };
        return { data: { ...store[idx] } } as never;
      });

    const postSpy = vi
      .spyOn(AXIOS_INSTANCE, "post")
      .mockImplementation(async (url: string, body?: unknown) => {
        if (url.endsWith("/reset")) {
          const parts = url.split("/");
          const id = parts[parts.length - 2];
          const idx = store.findIndex((t) => t.id === id);
          store[idx] = { ...store[idx], body: store[idx].default_body || store[idx].body };
          return { data: { ...store[idx] } } as never;
        }
        const payload = body as { title: string; shortcut?: string | null; body: string };
        const created: ConversaMessageTemplate = {
          id: "tpl-cust-new",
          workspace_id: "ws-tpl-1",
          key: "boas_vindas_nova",
          title: payload.title,
          description: null,
          category: "custom",
          shortcut: payload.shortcut || null,
          body: payload.body,
          default_body: null,
          required_variables: [],
          available_variables: ["nome_contato", "primeiro_nome", "empresa", "atendente"],
          is_system: false,
          is_active: true,
          sort_order: 2,
          created_at: "2026-12-01T00:00:00Z",
          updated_at: "2026-12-01T00:00:00Z",
        };
        store.push(created);
        return { data: created } as never;
      });

    const deleteSpy = vi
      .spyOn(AXIOS_INSTANCE, "delete")
      .mockImplementation(async (url: string) => {
        const id = url.split("/").pop()!;
        const idx = store.findIndex((t) => t.id === id);
        if (idx >= 0) store.splice(idx, 1);
        return { data: null } as never;
      });

    const user = userEvent.setup();
    render(
      <MessageTemplatesManagerModal
        open={true}
        onClose={vi.fn()}
        workspaceId="ws-tpl-1"
        workspaceName="RedePronta Telecom"
      />
    );

    const modal = await screen.findByTestId("message-templates-manager-modal");
    const textarea = await within(modal).findByTestId("tpl-body-textarea");

    // 1. Remover {{link}} dispara alerta e trava Salvar
    await user.clear(textarea);
    await user.type(textarea, "Mensagem sem variável obrigatória");
    expect(within(modal).getByTestId("tpl-missing-required-alert")).toBeInTheDocument();
    expect(within(modal).getByTestId("tpl-save-btn")).toBeDisabled();

    // 2. Inserir {{link}} via chip + aplicar negrito no preview
    await user.click(within(modal).getByTestId("tpl-var-chip-link"));
    await user.click(within(modal).getByRole("button", { name: "Negrito" }));
    expect(within(modal).queryByTestId("tpl-missing-required-alert")).toBeNull();
    expect(within(modal).getByTestId("tpl-save-btn")).toBeEnabled();

    const previewBubble = within(modal).getByTestId("tpl-live-preview-bubble");
    expect(previewBubble).toHaveTextContent(
      /https:\/\/softforge\.redepronta\.com\/c\/8eXTWeKN9I/
    );

    await user.click(within(modal).getByTestId("tpl-save-btn"));
    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalled();
    });

    // 3. Restaurar padrão no template de sistema
    await user.click(within(modal).getByTestId("tpl-reset-default-btn"));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tpl-1/conversa/message-templates/tpl-sys-1/reset"
      );
    });

    // 4. Criar e excluir template customizado
    await user.click(within(modal).getByTestId("tpl-new-btn"));
    await user.type(within(modal).getByLabelText("Título do template"), "Cobrança Amigável");
    await user.type(within(modal).getByLabelText("Atalho no chat"), "cobranca");
    await user.type(
      within(modal).getByTestId("tpl-body-textarea"),
      "Olá {{primeiro_nome}}, segue seu boleto."
    );
    await user.click(within(modal).getByTestId("tpl-save-btn"));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tpl-1/conversa/message-templates",
        expect.objectContaining({
          title: "Cobrança Amigável",
          shortcut: "cobranca",
        })
      );
    });

    await user.click(await within(modal).findByTestId("tpl-delete-btn"));
    await user.click(await within(modal).findByTestId("tpl-confirm-delete-btn"));
    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-tpl-1/conversa/message-templates/tpl-cust-new"
      );
    });
  });

  it("usa o template customizado auto_cadastro_link nos dois modais (preview, Copiar link, Copiar mensagem e Enviar no chat)", async () => {
    const customAutoCadastro: ConversaMessageTemplate = {
      ...SAMPLE_SYSTEM_TEMPLATE,
      body: "*Olá {{primeiro_nome}}!* Preencha em até {{validade}} ({{empresa}}): {{link}}",
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/message-templates")) {
        return { data: [customAutoCadastro] } as never;
      }
      return { data: [] } as never;
    });
    vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        id: "inv-99",
        token: "8eXTWeKN9I",
        default_role: "customer",
        roles: ["contact", "customer"],
        invite_mode: "basic_person",
        status: "pending",
        expires_at: "2026-12-10T00:00:00Z",
        registration_path: "/c/8eXTWeKN9I",
        created_by_name: "Ana Operadora",
        created_at: "2026-12-07T00:00:00Z",
      },
    } as never);

    const user = userEvent.setup();
    const clipboardSpy = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
    const sendContactSpy = vi.fn().mockResolvedValue(undefined);

    const { unmount } = render(
      <ConversaContactEditModal
        open={true}
        workspaceId="ws-tpl-1"
        contact={{
          id: "ct-99",
          name: "Maria Silva",
          name_source: "manual",
          phone: "5531999990000",
          wa_identity: "5531999990000@s.whatsapp.net",
          channel: "whatsapp",
          ficha: {},
        }}
        onClose={vi.fn()}
        onSaved={vi.fn()}
        onSendToChat={sendContactSpy}
      />
    );

    const autoSection = await screen.findByTestId("inline-auto-cadastro-section");
    await user.click(within(autoSection).getByRole("button", { name: "Gerar Link" }));

    const preview = await screen.findByTestId("inline-auto-cadastro-message-preview");
    expect(preview).toHaveTextContent("Olá Maria!");
    expect(preview).toHaveTextContent("24 horas");
    expect(preview).toHaveTextContent("RedePronta Telecom");
    expect(preview).toHaveTextContent("/c/8eXTWeKN9I");

    await user.click(within(autoSection).getByTestId("inline-copy-message-btn"));
    expect(clipboardSpy).toHaveBeenCalledWith(
      expect.stringContaining("*Olá Maria!* Preencha em até 24 horas (RedePronta Telecom):")
    );

    await user.click(within(autoSection).getByRole("button", { name: "Enviar no chat" }));
    await waitFor(() => {
      expect(sendContactSpy).toHaveBeenCalledWith(
        expect.stringContaining("*Olá Maria!* Preencha em até 24 horas (RedePronta Telecom):")
      );
    });

    unmount();

    const sendModalSpy = vi.fn().mockResolvedValue(undefined);
    render(
      <AutoCadastroInviteModal
        open={true}
        workspaceId="ws-tpl-1"
        presetRoles={["customer"]}
        conversaContact={{ id: "ct-99", name: "Maria Silva", phone: "5531999990000" }}
        onClose={vi.fn()}
        onSendToChat={sendModalSpy}
      />
    );

    await user.click(screen.getByRole("button", { name: "Gerar Link" }));
    const modalPreview = await screen.findByTestId("auto-cadastro-message-preview");
    expect(modalPreview).toHaveTextContent("Olá Maria!");
    expect(modalPreview).toHaveTextContent("/c/8eXTWeKN9I");

    await user.click(screen.getByTestId("auto-cadastro-copy-message-btn"));
    expect(clipboardSpy).toHaveBeenCalledWith(
      expect.stringContaining("*Olá Maria!* Preencha em até 24 horas (RedePronta Telecom):")
    );

    await user.click(screen.getByRole("button", { name: "Enviar no chat" }));
    await waitFor(() => {
      expect(sendModalSpy).toHaveBeenCalledWith(
        expect.stringContaining("*Olá Maria!* Preencha em até 24 horas (RedePronta Telecom):")
      );
    });
  });

  it("insere templates no ChatMessageComposer via atalho '/' e via menu '+' com variáveis substituídas", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/message-templates")) {
        return { data: [SAMPLE_SYSTEM_TEMPLATE, SAMPLE_CUSTOM_TEMPLATE] } as never;
      }
      return { data: [] } as never;
    });

    const user = userEvent.setup();
    const onSend = vi.fn().mockResolvedValue(true);

    render(
      <ChatMessageComposer
        workspaceId="ws-tpl-1"
        entityKey="th-tpl-1"
        sending={false}
        placeholder="Digite sua mensagem"
        templateContext={{
          contactName: "João Pedro",
          workspaceName: "RedePronta Telecom",
          agentName: "Ana Operadora",
        }}
        onSend={onSend}
        onOpenLocalFilePicker={vi.fn()}
        onOpenStoragePicker={vi.fn()}
      />
    );

    const textarea = screen.getByLabelText("Mensagem") as HTMLTextAreaElement;

    // 1. Inserção via atalho '/'
    await user.type(textarea, "/ola");
    const slashPopover = await screen.findByTestId("composer-slash-template-popover");
    expect(within(slashPopover).getByText("Saudação inicial")).toBeInTheDocument();

    await user.keyboard("{Enter}");
    expect(textarea.value).toBe("Olá *João*! Aqui é Ana Operadora da RedePronta Telecom.");

    // 2. Inserção via menu '+' -> Templates
    await user.clear(textarea);
    await user.click(screen.getByTestId("composer-more-options-btn"));
    await user.click(await screen.findByTestId("composer-templates-btn"));

    const popover = await screen.findByTestId("composer-templates-popover");
    await user.click(within(popover).getByTestId("composer-template-option-saudacao"));
    expect(textarea.value).toBe("Olá *João*! Aqui é Ana Operadora da RedePronta Telecom.");
  });
});
