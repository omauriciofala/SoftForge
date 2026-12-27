import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider, useRouter } from "@/core/router";
import { getRegisteredApps, getRegisteredFeatures } from "@/features/registry";
import {
  STORAGE_WEBMAIL_VIEW_MODE_KEY,
  WebmailReadingPane,
} from "../components/WebmailReadingPane";
import {
  cleanTopicSubject,
  computeDefaultTopicReplyTargets,
  extractTopicParticipants,
  splitEmailFreshAndQuoted,
} from "../utils/emailForumParser";
import { useWebmailSidebarContribution } from "../sidebar";
import { WebmailView } from "../WebmailView";
import {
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

const mockWs = {
  id: "ws-mail-1",
  name: "Rede Pronta",
  slug: "rdp",
  owner_id: "u-owner",
  role: "owner" as const,
  created_at: "2026-11-20T10:00:00Z",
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
    user: { id: "u-owner", full_name: "Mauricio", email: "usuario@example.com" },
    logout: vi.fn(),
  }),
}));

describe("App E-mail (`email` / `/mail/*`)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    window.history.replaceState(null, "", "/mail/inbox");
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string, config?: unknown) => {
      if (url.endsWith("/webmail/state")) {
        return {
          data: {
            configured: true,
            total_unread: 2,
            personal_unread: 1,
            shared_unread: 1,
            folder_unreads: { inbox: 1, drafts: 2, spam: 0 },
            personal_accounts: [
              {
                id: "acc-pessoal",
                workspace_id: "ws-mail-1",
                domain_id: "dom-1",
                email_address: "usuario@example.com",
                display_name: "Mauricio",
                stalwart_account_id: "p1",
                account_type: "personal",
                owner_user_id: "u-owner",
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 1,
                session_state: "s1",
                effective_signature: null,
                members: [],
              },
            ],
            shared_accounts: [
              {
                id: "acc-1",
                workspace_id: "ws-mail-1",
                domain_id: "dom-1",
                email_address: "contato@uai21.com",
                display_name: "Contato UAI21",
                stalwart_account_id: "c",
                account_type: "shared",
                owner_user_id: null,
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 1,
                session_state: "s1",
                effective_signature: null,
                members: [],
              },
            ],
            accounts: [
              {
                id: "acc-pessoal",
                workspace_id: "ws-mail-1",
                domain_id: "dom-1",
                email_address: "usuario@example.com",
                display_name: "Mauricio",
                stalwart_account_id: "p1",
                account_type: "personal",
                owner_user_id: "u-owner",
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 1,
                session_state: "s1",
                effective_signature: null,
                members: [],
              },
              {
                id: "acc-1",
                workspace_id: "ws-mail-1",
                domain_id: "dom-1",
                email_address: "contato@uai21.com",
                display_name: "Contato UAI21",
                stalwart_account_id: "c",
                account_type: "shared",
                owner_user_id: null,
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 1,
                session_state: "s1",
                effective_signature: null,
                members: [],
              },
            ],
            custom_mailboxes: [
              {
                id: "mb-proj",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                name: "Projetos",
                role: null,
                parent_id: null,
                total_emails: 1,
                unread_emails: 0,
                total_threads: 1,
                unread_threads: 0,
                is_system: false,
              },
            ],
            personal_smtp: {
              is_configured: false,
              is_enabled: false,
              from_email: "usuario@example.com",
              from_name: "Mauricio",
              smtp_host: null,
              smtp_port: 587,
              security: "starttls",
              smtp_username: null,
              last_tested_at: null,
              last_test_status: null,
              last_test_error: null,
            },
          },
        } as never;
      }
      if (url.endsWith("/webmail/smtp-config")) {
        return {
          data: {
            is_configured: false,
            is_enabled: true,
            from_email: "usuario@example.com",
            from_name: "Mauricio",
            smtp_host: "",
            smtp_port: 587,
            security: "starttls",
            smtp_username: "usuario@example.com",
            has_password: false,
            last_tested_at: null,
            last_test_status: null,
            last_test_error: null,
          },
        } as never;
      }
      if (url.includes("/webmail/threads/")) {
        return {
          data: {
            thread_id: "th-1",
            account_id: "acc-pessoal",
            account_email: "usuario@example.com",
            subject: "Contrato Novo Cliente",
            messages: [
              {
                id: "em-1",
                thread_id: "th-1",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                subject: "Contrato Novo Cliente",
                from_addresses: [{ name: "Ana Silva", email: "ana@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                cc_addresses: [],
                bcc_addresses: [],
                reply_to_addresses: [],
                received_at: "2026-11-20T15:00:00Z",
                sent_at: "2026-11-20T15:00:00Z",
                is_unread: true,
                is_starred: false,
                is_draft: false,
                mailbox_ids: ["mb-inbox"],
                html_body: "<p>Olá, segue documento.</p>",
                text_body: "Olá, segue documento.",
                attachments: [
                  {
                    blob_id: "blob-1",
                    part_id: "2",
                    name: "contrato.pdf",
                    content_type: "application/pdf",
                    size: 2048,
                    cid: null,
                    is_inline: false,
                  },
                ],
                message_id_header: ["<m1@cliente.com>"],
                references: [],
                sender_person_id: null,
                sender_person_name: null,
              },
            ],
          },
        } as never;
      }
      if (url.includes("/webmail/threads")) {
        const reqScope =
          (config as { params?: { scope?: string } })?.params?.scope || "personal";
        return {
          data: {
            items: [
              {
                thread_id: "th-1",
                latest_email_id: "em-1",
                account_id: reqScope === "shared" ? "acc-1" : "acc-pessoal",
                account_email:
                  reqScope === "shared" ? "contato@uai21.com" : "usuario@example.com",
                account_display_name:
                  reqScope === "shared" ? "Contato UAI21" : "Mauricio",
                subject:
                  reqScope === "shared"
                    ? "Atendimento Equipe"
                    : "Contrato Novo Cliente",
                preview: "Olá, segue documento.",
                from_addresses: [{ name: "Ana Silva", email: "ana@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                received_at: "2026-11-20T15:00:00Z",
                sent_at: "2026-11-20T15:00:00Z",
                is_unread: true,
                is_starred: false,
                has_attachment: true,
                message_count: 1,
                mailbox_ids: ["mb-inbox"],
                sender_person_id: null,
                sender_person_name: null,
              },
            ],
            total: 1,
            has_more: false,
          },
        } as never;
      }
      if (url.includes("/webmail/admin/domains")) {
        return {
          data: [
            {
              id: "dom-1",
              workspace_id: "ws-mail-1",
              domain_name: "uai21.com",
              stalwart_domain_id: "b",
              description: "UAI21",
              catch_all_address: "contato@uai21.com",
              dns_zone_cache: null,
              dns_records: [],
              is_active: true,
              created_at: "2026-11-20T10:00:00Z",
            },
          ],
        } as never;
      }
      if (url.includes("/webmail/admin/accounts")) return { data: [] } as never;
      if (url.includes("/webmail/signatures")) return { data: [] } as never;
      return { data: [] } as never;
    });
    vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: { updated_count: 1, action: "mark_read" },
    } as never);
  });

  afterEach(() => {
    cleanup();
    window.localStorage.clear();
  });

  it("registra App email no registry com Compartilhado e Pasta e propaga as views virtuais", () => {
    const apps = getRegisteredApps(getRegisteredFeatures());
    const emailApp = apps.find((a) => a.id === "email");
    expect(emailApp).toBeDefined();
    expect(emailApp?.slug).toBe("mail");
    expect(emailApp?.features.map((f) => f.id)).toContain("webmail");
    expect(emailApp?.features.map((f) => f.id)).toContain("webmail_shared");
    expect(emailApp?.features.map((f) => f.id)).toContain("webmail_folder");
    expect(emailApp?.features.map((f) => f.id)).toContain("webmail_starred");
    expect(emailApp?.features.map((f) => f.id)).toContain("webmail_config");
  });

  it("elimina sub-sidebar <aside> interna, exibe Escrever/Engrenagem no topo e alerta SMTP no Composer pessoal", async () => {
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <RouterProvider>
          <ShellDrawerProvider workspaceRole="owner" pathname="/mail/inbox">
            <TestShellDrawerTrigger />
            <div data-testid="webmail-page-body">
              <WebmailView />
            </div>
          </ShellDrawerProvider>
        </RouterProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Contrato Novo Cliente")).toBeInTheDocument();
    });

    // Sub-sidebar redundante removida completamente do WebmailView
    expect(container.querySelector("aside")).toBeNull();
    expect(
      within(screen.getByTestId("webmail-page-body")).queryByRole("button", {
        name: /Configurações de E-mail/i,
      })
    ).toBeNull();
    expect(screen.getByRole("button", { name: /^Escrever$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Configurações de E-mail/i })).toBeInTheDocument();

    fireEvent.click(screen.getByText("Contrato Novo Cliente"));
    await waitFor(() => {
      expect(screen.getByTestId("webmail-topic-timeline")).toBeInTheDocument();
      expect(screen.getByText("contrato.pdf")).toBeInTheDocument();
      expect(screen.getByText("Guardar em Arquivos")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Escrever$/i }));
    const composerDock = screen.getByTestId("webmail-composer-dock");
    expect(within(composerDock).getByText("Nova mensagem")).toBeInTheDocument();
    expect(
      within(composerDock).getByText(/Configure e ative seu SMTP Pessoal/i)
    ).toBeInTheDocument();
    expect(
      within(composerDock).getByRole("button", { name: "Configurar SMTP" })
    ).toBeInTheDocument();
    expect(within(composerDock).getByRole("button", { name: "Enviar" })).toBeDisabled();
    fireEvent.click(within(composerDock).getByTitle("Minimizar"));
    expect(within(composerDock).getByTitle("Restaurar")).toBeInTheDocument();
  });

  it("renderiza abas rápidas de pasta em /mail/compartilhado e alternador Caixa Compartilhada vs Meu Usuário", async () => {
    window.history.replaceState(null, "", "/mail/compartilhado");
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={qc}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Atendimento Equipe")).toBeInTheDocument();
    });
    expect(screen.getByRole("tab", { name: "Entrada" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Enviados" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Rascunhos" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Arquivo" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Lixeira" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /^Escrever$/i }));
    expect(screen.getByRole("button", { name: "Caixa Compartilhada" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Meu Usuário" })).toBeInTheDocument();
  });

  it("renderiza /mail/config/smtp com from_email travado no e-mail do usuário e botões Testar Conexão e Salvar", async () => {
    window.history.replaceState(null, "", "/mail/config/smtp");
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={qc}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );

    const fromInput = (await screen.findByLabelText(/E-mail Remetente/i)) as HTMLInputElement;
    expect(fromInput.value).toBe("usuario@example.com");
    expect(fromInput.readOnly).toBe(true);
    expect(screen.getByRole("button", { name: /Testar Conexão/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Salvar" })).toBeInTheDocument();
  });

  it("renderiza seletor E-mail Pega-Tudo (Catch-All) na aba Domínios & DKIM em /mail/config/dominios", async () => {
    window.history.replaceState(null, "", "/mail/config/dominios");
    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={qc}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("uai21.com")).toBeInTheDocument();
      expect(screen.getByText("E-mail Pega-Tudo (Catch-All)")).toBeInTheDocument();
    });
  });

  it("ocupa 100% da largura/altura útil, recolhe lista com localStorage, aplica acordeão e oculta anexos inline", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/webmail/state")) {
        return {
          data: {
            configured: true,
            total_unread: 1,
            personal_unread: 1,
            shared_unread: 0,
            folder_unreads: { inbox: 1 },
            personal_accounts: [
              {
                id: "acc-pessoal",
                workspace_id: "ws-mail-1",
                domain_id: "dom-1",
                email_address: "usuario@example.com",
                display_name: "Mauricio",
                stalwart_account_id: "p1",
                account_type: "personal",
                owner_user_id: "u-owner",
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 1,
                session_state: "s1",
                effective_signature: null,
                members: [],
              },
            ],
            shared_accounts: [],
            accounts: [
              {
                id: "acc-pessoal",
                workspace_id: "ws-mail-1",
                domain_id: "dom-1",
                email_address: "usuario@example.com",
                display_name: "Mauricio",
                stalwart_account_id: "p1",
                account_type: "personal",
                owner_user_id: "u-owner",
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 1,
                session_state: "s1",
                effective_signature: null,
                members: [],
              },
            ],
            custom_mailboxes: [],
            personal_smtp: {
              is_configured: true,
              is_enabled: true,
              from_email: "usuario@example.com",
              from_name: "Mauricio",
            },
          },
        } as never;
      }
      if (url.includes("/webmail/threads/")) {
        return {
          data: {
            thread_id: "th-1",
            account_id: "acc-pessoal",
            account_email: "usuario@example.com",
            subject: "Contrato com Assinatura Inline",
            messages: [
              {
                id: "em-1",
                thread_id: "th-1",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                subject: "Contrato com Assinatura Inline",
                from_addresses: [{ name: "Primeiro Remetente", email: "um@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                cc_addresses: [],
                bcc_addresses: [],
                reply_to_addresses: [],
                received_at: "2026-11-20T14:00:00Z",
                sent_at: "2026-11-20T14:00:00Z",
                is_unread: false,
                is_starred: false,
                is_draft: false,
                mailbox_ids: ["mb-inbox"],
                html_body: "<p>Primeira mensagem da thread</p>",
                text_body: "Primeira mensagem da thread",
                attachments: [],
                message_id_header: ["<m1@cliente.com>"],
                references: [],
                sender_person_id: null,
                sender_person_name: null,
              },
              {
                id: "em-2",
                thread_id: "th-1",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                subject: "Re: Contrato com Assinatura Inline",
                from_addresses: [{ name: "Segundo Remetente", email: "dois@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                cc_addresses: [],
                bcc_addresses: [],
                reply_to_addresses: [],
                received_at: "2026-11-20T15:00:00Z",
                sent_at: "2026-11-20T15:00:00Z",
                is_unread: false,
                is_starred: false,
                is_draft: false,
                mailbox_ids: ["mb-inbox"],
                html_body: '<p>Segunda mensagem <img src="data:image/png;base64,AAAA" /></p>',
                text_body: "Segunda mensagem",
                attachments: [
                  {
                    blob_id: "blob-inline-1",
                    part_id: "2",
                    name: "assinatura.png",
                    content_type: "image/png",
                    size: 120,
                    cid: "sig@cliente.com",
                    is_inline: true,
                  },
                  {
                    blob_id: "blob-real-1",
                    part_id: "3",
                    name: "contrato-assinado.pdf",
                    content_type: "application/pdf",
                    size: 2048,
                    cid: null,
                    is_inline: false,
                  },
                ],
                message_id_header: ["<m2@cliente.com>"],
                references: ["<m1@cliente.com>"],
                sender_person_id: null,
                sender_person_name: null,
              },
            ],
          },
        } as never;
      }
      if (url.includes("/webmail/threads")) {
        return {
          data: {
            items: [
              {
                thread_id: "th-1",
                latest_email_id: "em-2",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                account_display_name: "Mauricio",
                subject: "Contrato com Assinatura Inline",
                preview: "Segunda mensagem",
                from_addresses: [{ name: "Segundo Remetente", email: "dois@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                received_at: "2026-11-20T15:00:00Z",
                sent_at: "2026-11-20T15:00:00Z",
                is_unread: false,
                is_starred: false,
                has_attachment: true,
                message_count: 2,
                mailbox_ids: ["mb-inbox"],
                sender_person_id: null,
                sender_person_name: null,
              },
            ],
            total: 1,
            has_more: false,
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Contrato com Assinatura Inline")).toBeInTheDocument();
    });

    // Container raiz 100% horizontal e lista compacta
    const rootEl = screen.getByTestId("webmail-root");
    expect(rootEl.className).toContain("flex-1");
    expect(rootEl.className).toContain("w-full");
    expect(rootEl.className).toContain("min-w-0");

    const listEl = screen.getByTestId("webmail-thread-list");
    expect(listEl.className).toContain("md:w-80");
    expect(listEl.className).toContain("lg:w-[340px]");
    // Nenhuma conversa selecionada ainda -> lista permanece visível
    expect(listEl.className).toContain("flex");
    expect(listEl.className).not.toContain("md:flex");

    // Seleciona a conversa (abre em Modo Tópico por padrão) e alterna para Visão Clássica
    fireEvent.click(screen.getByText("Contrato com Assinatura Inline"));

    await waitFor(() => {
      expect(screen.getByTestId("webmail-view-mode-classic")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByTestId("webmail-view-mode-classic"));
    expect(window.localStorage.getItem(STORAGE_WEBMAIL_VIEW_MODE_KEY)).toBe("classic");

    await waitFor(() => {
      expect(screen.getByText("Anexos (1)")).toBeInTheDocument();
    });

    // Anexos iniciam recolhidos por padrão
    const toggleAttBtn1 = screen.getByTestId("webmail-toggle-attachments-btn");
    expect(toggleAttBtn1).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByTestId("webmail-attachments-list")).toBeNull();
    expect(screen.queryByText("contrato-assinado.pdf")).toBeNull();

    // Expandir revela apenas anexo real (imagem inline continua ocultada)
    fireEvent.click(toggleAttBtn1);
    expect(toggleAttBtn1).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByTestId("webmail-attachments-list")).toBeInTheDocument();
    expect(screen.getByText("contrato-assinado.pdf")).toBeInTheDocument();
    expect(screen.queryByText("assinatura.png")).toBeNull();

    // Clicar novamente recolhe os anexos
    fireEvent.click(toggleAttBtn1);
    expect(screen.queryByTestId("webmail-attachments-list")).toBeNull();

    // Iframe usa flex-1 (sem altura fixa h-[360px])
    const iframesInitial = container.querySelectorAll("iframe");
    expect(iframesInitial).toHaveLength(1);
    expect(iframesInitial[0].className).toContain("flex-1");
    expect(iframesInitial[0].className).not.toContain("h-[360px]");
    expect(iframesInitial[0].getAttribute("srcdoc")).toContain("data:image/png;base64,AAAA");

    // Acordeão estrito: clicar na 1ª mensagem abre a 1ª e recolhe automaticamente a 2ª
    fireEvent.click(screen.getByText("Primeiro Remetente"));
    const iframesAfterAccordion = container.querySelectorAll("iframe");
    expect(iframesAfterAccordion).toHaveLength(1);
    expect(iframesAfterAccordion[0].getAttribute("srcdoc")).toContain(
      "Primeira mensagem da thread"
    );

    // Recolher e reexibir lista com persistência em localStorage
    const toggleBtn = screen.getByTestId("webmail-toggle-list-btn");
    fireEvent.click(toggleBtn);
    expect(window.localStorage.getItem("softforge_webmail_list_collapsed")).toBe("1");
    expect(listEl.className).toContain("hidden");
    expect(listEl.className).not.toContain("md:flex");

    fireEvent.click(screen.getByTestId("webmail-toggle-list-btn"));
    expect(window.localStorage.getItem("softforge_webmail_list_collapsed")).toBe("0");
    expect(listEl.className).toContain("md:flex");
  });

  it("exibe a barra 'Não é spam' na pasta Spam e move a mensagem para a Caixa de Entrada ao clicar", async () => {
    window.history.replaceState(null, "", "/mail/spam");
    const postSpy = vi
      .spyOn(AXIOS_INSTANCE, "post")
      .mockImplementation(async () => {
        return {
          data: {
            updated_count: 1,
            action: "not_spam",
            allowlisted_senders: ["spam@cliente.com"],
          },
        } as never;
      });

    const personalAccount = {
      id: "acc-pessoal",
      workspace_id: "ws-mail-1",
      domain_id: "dom-1",
      email_address: "usuario@example.com",
      display_name: "Mauricio",
      stalwart_account_id: "p1",
      account_type: "personal",
      owner_user_id: "u-owner",
      person_id: null,
      aliases: [],
      quota_bytes: 0,
      used_quota_bytes: 0,
      is_active: true,
      can_send: true,
      can_manage: true,
      unread_count: 1,
      session_state: "s1",
      effective_signature: null,
      members: [],
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/webmail/state")) {
        return {
          data: {
            configured: true,
            total_unread: 1,
            personal_unread: 1,
            shared_unread: 0,
            folder_unreads: { inbox: 0, drafts: 0, spam: 1 },
            personal_accounts: [personalAccount],
            shared_accounts: [],
            accounts: [personalAccount],
            custom_mailboxes: [],
            personal_smtp: {
              is_configured: true,
              is_enabled: true,
              from_email: "usuario@example.com",
              from_name: "Mauricio",
            },
          },
        } as never;
      }
      if (url.includes("/webmail/threads/")) {
        return {
          data: {
            thread_id: "th-spam",
            account_id: "acc-pessoal",
            account_email: "usuario@example.com",
            subject: "Oferta imperdível",
            messages: [
              {
                id: "em-spam-1",
                thread_id: "th-spam",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                subject: "Oferta imperdível",
                from_addresses: [{ name: "Spammer", email: "spam@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                cc_addresses: [],
                bcc_addresses: [],
                reply_to_addresses: [],
                received_at: "2026-11-20T14:00:00Z",
                sent_at: "2026-11-20T14:00:00Z",
                is_unread: false,
                is_starred: false,
                is_draft: false,
                mailbox_ids: ["mb-junk"],
                html_body: "<p>Oferta imperdível</p>",
                text_body: "Oferta imperdível",
                attachments: [],
                message_id_header: ["<spam-1@cliente.com>"],
                references: [],
                sender_person_id: null,
                sender_person_name: null,
              },
            ],
          },
        } as never;
      }
      if (url.includes("/webmail/threads")) {
        return {
          data: {
            items: [
              {
                thread_id: "th-spam",
                latest_email_id: "em-spam-1",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                account_display_name: "Mauricio",
                subject: "Oferta imperdível",
                preview: "Oferta imperdível",
                from_addresses: [{ name: "Spammer", email: "spam@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                received_at: "2026-11-20T14:00:00Z",
                sent_at: "2026-11-20T14:00:00Z",
                is_unread: false,
                is_starred: false,
                has_attachment: false,
                message_count: 1,
                mailbox_ids: ["mb-junk"],
                sender_person_id: null,
                sender_person_name: null,
              },
            ],
            total: 1,
            has_more: false,
          },
        } as never;
      }
      return { data: {} } as never;
    });

    const qc = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={qc}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Spammer")).toBeInTheDocument();
    });
    fireEvent.click(screen.getByText("Spammer"));

    await waitFor(() => {
      expect(screen.getByTestId("webmail-not-spam-bar")).toBeInTheDocument();
    });
    const notSpamBtn = screen.getByTestId("webmail-not-spam-btn");
    expect(notSpamBtn.textContent).toContain("Não é spam");

    fireEvent.click(notSpamBtn);

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        expect.stringContaining("/webmail/messages/actions"),
        expect.objectContaining({
          action: "not_spam",
          targets: [
            expect.objectContaining({
              account_id: "acc-pessoal",
              email_ids: ["em-spam-1"],
              sender_emails: ["spam@cliente.com"],
            }),
          ],
        })
      );
    });
  });

  it("emite slugs curtos na sidebar, redireciona URLs legadas com replace:true e sincroniza rename/exclusão de pasta", async () => {
    let customFolderName = "Projetos";
    let customFolderSlug = "projetos";

    const buildSlugState = () => {
      const personalAcc = {
        id: "acc-pessoal",
        workspace_id: "ws-mail-1",
        domain_id: "dom-1",
        email_address: "usuario@example.com",
        slug: "mauricio",
        display_name: "Mauricio",
        stalwart_account_id: "p1",
        account_type: "personal",
        owner_user_id: "u-owner",
        person_id: null,
        aliases: [],
        quota_bytes: 0,
        used_quota_bytes: 0,
        is_active: true,
        can_send: true,
        can_manage: true,
        unread_count: 1,
        session_state: "s1",
        effective_signature: null,
        members: [],
      };
      const sharedAcc = {
        id: "acc-1",
        workspace_id: "ws-mail-1",
        domain_id: "dom-1",
        email_address: "contato@uai21.com",
        slug: "contato",
        display_name: "Contato UAI21",
        stalwart_account_id: "c",
        account_type: "shared",
        owner_user_id: null,
        person_id: null,
        aliases: [],
        quota_bytes: 0,
        used_quota_bytes: 0,
        is_active: true,
        can_send: true,
        can_manage: true,
        unread_count: 1,
        session_state: "s1",
        effective_signature: null,
        members: [],
      };
      return {
        configured: true,
        total_unread: 2,
        personal_unread: 1,
        shared_unread: 1,
        folder_unreads: { inbox: 1, drafts: 0, spam: 0 },
        personal_accounts: [personalAcc],
        shared_accounts: [sharedAcc],
        accounts: [personalAcc, sharedAcc],
        custom_mailboxes: [
          {
            id: "mb-proj",
            slug: customFolderSlug,
            account_id: "acc-pessoal",
            account_slug: "mauricio",
            account_email: "usuario@example.com",
            name: customFolderName,
            role: null,
            parent_id: null,
            total_emails: 1,
            unread_emails: 0,
            total_threads: 1,
            unread_threads: 0,
            is_system: false,
          },
        ],
        personal_smtp: {
          is_configured: true,
          is_enabled: true,
          from_email: "usuario@example.com",
          from_name: "Mauricio",
        },
      };
    };

    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/webmail/state")) {
        return { data: buildSlugState() } as never;
      }
      if (url.includes("/webmail/threads")) {
        return { data: { items: [], total: 0, has_more: false } } as never;
      }
      return { data: [] } as never;
    });

    const patchSpy = vi
      .spyOn(AXIOS_INSTANCE, "patch")
      .mockImplementation(async (_url: string, body?: unknown) => {
        const nextName = String((body as { name?: string })?.name || "Contratos Ativos");
        customFolderName = nextName;
        customFolderSlug = "contratos-ativos";
        return { data: null } as never;
      });

    const deleteSpy = vi.spyOn(AXIOS_INSTANCE, "delete").mockResolvedValue({ data: null } as never);

    // 1. Sidebar emite /mail/inbox/mauricio, /mail/compartilhado/contato e /mail/pasta/mauricio/projetos
    const SidebarProbe = () => {
      const { pathname, navigate } = useRouter();
      const contrib = useWebmailSidebarContribution({
        workspaceId: mockWs.id,
        pathname,
        navigate,
      });
      return (
        <div>
          <span data-testid="probe-personal-href">
            {contrib?.itemsByFeatureId?.webmail?.subItems?.[0]?.href || ""}
          </span>
          <span data-testid="probe-shared-href">
            {contrib?.itemsByFeatureId?.webmail_shared?.subItems?.[0]?.href || ""}
          </span>
          <span data-testid="probe-folder-href">
            {contrib?.extraSections?.[0]?.items?.[0]?.href || ""}
          </span>
          <span data-testid="probe-breadcrumb">{contrib?.breadcrumbSuffix || ""}</span>
        </div>
      );
    };

    window.history.replaceState(null, "", "/mail/pasta/acc-pessoal/mb-proj");
    const qc1 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const sidebarRender = render(
      <QueryClientProvider client={qc1}>
        <RouterProvider>
          <SidebarProbe />
        </RouterProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("probe-personal-href").textContent).toBe("/mail/inbox/mauricio");
      expect(screen.getByTestId("probe-shared-href").textContent).toBe("/mail/compartilhado/contato");
      expect(screen.getByTestId("probe-folder-href").textContent).toBe("/mail/pasta/mauricio/projetos");
      expect(screen.getByTestId("probe-breadcrumb").textContent).toBe("Projetos");
    });
    sidebarRender.unmount();

    // 2. Redirect silencioso /mail/inbox/<uuid> -> /mail/inbox/mauricio
    const replaceStateSpy = vi.spyOn(window.history, "replaceState");
    window.history.replaceState(null, "", "/mail/inbox/acc-pessoal");
    replaceStateSpy.mockClear();
    const qc2 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const inboxRender = render(
      <QueryClientProvider client={qc2}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );
    await waitFor(() => {
      expect(window.location.pathname).toBe("/mail/inbox/mauricio");
    });
    expect(replaceStateSpy).toHaveBeenCalledWith(null, "", "/mail/inbox/mauricio");
    inboxRender.unmount();

    // 3. Redirect silencioso /mail/compartilhado/<uuid> -> /mail/compartilhado/contato
    window.history.replaceState(null, "", "/mail/compartilhado/acc-1");
    replaceStateSpy.mockClear();
    const qc3 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const sharedRender = render(
      <QueryClientProvider client={qc3}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );
    await waitFor(() => {
      expect(window.location.pathname).toBe("/mail/compartilhado/contato");
    });
    expect(replaceStateSpy).toHaveBeenCalledWith(null, "", "/mail/compartilhado/contato");
    sharedRender.unmount();

    // 4. Redirect /mail/pasta/<uuid>/mb-proj -> /mail/pasta/mauricio/projetos + rename -> /mail/pasta/mauricio/contratos-ativos + delete -> /mail/inbox
    window.history.replaceState(null, "", "/mail/pasta/acc-pessoal/mb-proj");
    replaceStateSpy.mockClear();
    const qc4 = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc4}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/mail/pasta/mauricio/projetos");
    });
    expect(replaceStateSpy).toHaveBeenCalledWith(null, "", "/mail/pasta/mauricio/projetos");
    expect(screen.getByRole("heading", { level: 1, name: "Projetos" })).toBeInTheDocument();
    expect(
      getSpy.mock.calls.some(
        (call) =>
          String(call[0]).includes("/webmail/threads") &&
          ((call[1] as { params?: { folder?: string; account_id?: string } })?.params?.folder ===
            "custom:mb-proj") &&
          ((call[1] as { params?: { account_id?: string } })?.params?.account_id === "acc-pessoal")
      )
    ).toBe(true);

    replaceStateSpy.mockClear();
    window.dispatchEvent(
      new CustomEvent("softforge:webmail-rename-folder", {
        detail: buildSlugState().custom_mailboxes[0],
      })
    );
    const renameInput = (await screen.findByPlaceholderText(
      "Ex.: Financeiro, Contratos"
    )) as HTMLInputElement;
    fireEvent.change(renameInput, { target: { value: "Contratos Ativos" } });
    fireEvent.click(screen.getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        expect.stringContaining("/webmail/mailboxes/acc-pessoal/mb-proj"),
        { name: "Contratos Ativos" }
      );
      expect(window.location.pathname).toBe("/mail/pasta/mauricio/contratos-ativos");
    });
    expect(replaceStateSpy).toHaveBeenCalledWith(null, "", "/mail/pasta/mauricio/contratos-ativos");
    expect(
      await screen.findByRole("heading", { level: 1, name: "Contratos Ativos" })
    ).toBeInTheDocument();

    window.dispatchEvent(
      new CustomEvent("softforge:webmail-delete-folder", {
        detail: buildSlugState().custom_mailboxes[0],
      })
    );
    await waitFor(() => {
      expect(deleteSpy).toHaveBeenCalledWith(
        expect.stringContaining("/webmail/mailboxes/acc-pessoal/mb-proj")
      );
      expect(window.location.pathname).toBe("/mail/inbox");
    });
  });

  it("permite selecionar remetente autorizado em /mail/config/smtp e preencher preset local (Stalwart)", async () => {
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation((async (url: string) => {
      if (url.endsWith("/webmail/state")) {
        return {
          data: {
            configured: true,
            total_unread: 0,
            personal_unread: 0,
            shared_unread: 0,
            folder_unreads: { inbox: 0, drafts: 0, spam: 0 },
            personal_accounts: [],
            shared_accounts: [],
            accounts: [],
            custom_mailboxes: [],
            personal_smtp: null,
          },
        } as never;
      }
      if (url.endsWith("/webmail/smtp-config")) {
        return {
          data: {
            is_configured: false,
            is_enabled: true,
            from_email: "usuario@example.com",
            allowed_from_emails: [
              "usuario@example.com",
              "operador@uai21.com",
              "diretoria@uai21.com",
            ],
            local_smtp_preset: {
              from_email: "operador@uai21.com",
              smtp_host: "mail.uai21.com",
              smtp_port: 465,
              security: "ssl",
              smtp_username: "operador@uai21.com",
            },
            from_name: "Mauricio",
            smtp_host: "",
            smtp_port: 587,
            security: "starttls",
            smtp_username: "usuario@example.com",
            has_password: false,
          },
        } as never;
      }
      if (
        url.endsWith("/signatures") ||
        url.endsWith("/admin/domains") ||
        url.endsWith("/admin/accounts") ||
        url.endsWith("/members") ||
        url.includes("/mailboxes")
      ) {
        return { data: [] } as never;
      }
      return { data: { items: [], total: 0, has_more: false } } as never;
    }) as never);

    const putSpy = vi.spyOn(AXIOS_INSTANCE, "put").mockResolvedValueOnce({
      data: {
        is_configured: true,
        is_enabled: true,
        from_email: "operador@uai21.com",
        allowed_from_emails: [
          "usuario@example.com",
          "operador@uai21.com",
          "diretoria@uai21.com",
        ],
        local_smtp_preset: {
          from_email: "operador@uai21.com",
          smtp_host: "mail.uai21.com",
          smtp_port: 465,
          security: "ssl",
          smtp_username: "operador@uai21.com",
        },
        from_name: "Mauricio",
        smtp_host: "mail.uai21.com",
        smtp_port: 465,
        security: "ssl",
        smtp_username: "operador@uai21.com",
        has_password: true,
      },
    } as never);

    window.history.replaceState(null, "", "/mail/config/smtp");
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );

    const fromSelect = (await screen.findByLabelText(/E-mail Remetente \(De\)/i)) as HTMLSelectElement;
    expect(fromSelect.tagName).toBe("SELECT");

    const presetBtn = await screen.findByRole("button", {
      name: /Usar servidor local \(Stalwart\)/i,
    });
    fireEvent.click(presetBtn);

    expect(fromSelect.value).toBe("operador@uai21.com");
    expect((screen.getByLabelText(/Servidor SMTP \(Host\)/i) as HTMLInputElement).value).toBe(
      "mail.uai21.com"
    );
    expect((screen.getByLabelText(/Porta/i) as HTMLInputElement).value).toBe("465");
    expect((screen.getByLabelText(/Usuário SMTP/i) as HTMLInputElement).value).toBe(
      "operador@uai21.com"
    );
    expect(
      screen.getByText(/Enviar e-mail de teste para operador@uai21\.com/i)
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/Senha SMTP/i), {
      target: { value: "senha-forte-uai21" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Salvar" }));

    await waitFor(() => {
      expect(putSpy).toHaveBeenCalledWith(
        expect.stringContaining("/webmail/smtp-config"),
        expect.objectContaining({
          from_email: "operador@uai21.com",
          smtp_host: "mail.uai21.com",
          smtp_port: 465,
          security: "ssl",
          smtp_username: "operador@uai21.com",
          smtp_password: "senha-forte-uai21",
        })
      );
    });
  });

  it("NVJ-DYN: separa seções independentes (Endereços/Corpo/Anexos), usa dropdown Portal Responder ▾ na toolbar superior e remove barra do rodapé", async () => {
    window.localStorage.setItem(STORAGE_WEBMAIL_VIEW_MODE_KEY, "classic");
    const onReplyAction = vi.fn();
    render(
      <WebmailReadingPane
        loading={false}
        onReplyAction={onReplyAction}
        onMessageAction={vi.fn()}
        onDownloadAttachment={vi.fn()}
        onSaveAttachmentToStorage={vi.fn().mockResolvedValue(null)}
        onOpenPersonModal={vi.fn()}
        thread={{
          thread_id: "th-nvj-1",
          account_id: "acc-pessoal",
          account_email: "usuario@example.com",
          subject: "Proposta Comercial",
          messages: [
            {
              id: "msg-single",
              thread_id: "th-nvj-1",
              account_id: "acc-pessoal",
              account_email: "usuario@example.com",
              subject: "Proposta Comercial",
              from_addresses: [{ name: "Alice Remetente", email: "alice@cliente.com" }],
              to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
              cc_addresses: [],
              bcc_addresses: [],
              reply_to_addresses: [],
              received_at: "2026-11-28T10:00:00Z",
              sent_at: "2026-11-28T10:00:00Z",
              is_unread: false,
              is_starred: false,
              is_draft: false,
              mailbox_ids: ["mb-inbox"],
              html_body: "<p>Primeira mensagem individual</p>",
              text_body: "Primeira mensagem individual",
              attachments: [],
              message_id_header: ["<m1@cliente.com>"],
              references: [],
              sender_person_id: null,
              sender_person_name: null,
            },
            {
              id: "msg-multi",
              thread_id: "th-nvj-1",
              account_id: "acc-pessoal",
              account_email: "usuario@example.com",
              subject: "Re: Proposta Comercial",
              from_addresses: [{ name: "Bruno Diretor", email: "bruno@cliente.com" }],
              to_addresses: [
                { name: "Mauricio", email: "usuario@example.com" },
                { name: "Financeiro", email: "fin@redepronta.com" },
              ],
              cc_addresses: [{ name: "Jurídico", email: "juridico@cliente.com" }],
              bcc_addresses: [],
              reply_to_addresses: [],
              received_at: "2026-11-28T11:30:00Z",
              sent_at: "2026-11-28T11:30:00Z",
              is_unread: false,
              is_starred: false,
              is_draft: false,
              mailbox_ids: ["mb-inbox"],
              html_body: "<p>Segunda mensagem com Cc e anexo</p>",
              text_body: "Segunda mensagem com Cc e anexo",
              attachments: [
                {
                  part_id: "part-1",
                  blob_id: "blob-1",
                  name: "minuta.pdf",
                  content_type: "application/pdf",
                  size: 2048,
                  cid: null,
                  is_inline: false,
                },
              ],
              message_id_header: ["<m2@cliente.com>"],
              references: ["<m1@cliente.com>"],
              sender_person_id: "pes-1",
              sender_person_name: "Bruno Cliente",
              sender_person_slug: "bruno-cliente",
            },
          ],
        }}
        onNavigate={vi.fn()}
      />
    );

    // 1. Toolbar do rodapé removida: existe apenas 1 botão Responder e 1 botão Encaminhar na tela
    expect(screen.getAllByRole("button", { name: /^Responder$/i })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: /^Encaminhar$/i })).toHaveLength(1);
    expect(screen.queryByRole("button", { name: /^Responder a todos$/i })).toBeNull();

    // 2. Mensagem ativa inicia sendo a última (msg-multi) com 3 seções independentes
    const addrSection = screen.getByTestId("webmail-addresses-section");
    const bodySection = screen.getByTestId("webmail-body-section");
    const attSection = screen.getByTestId("webmail-attachments-section");
    expect(addrSection).toBeInTheDocument();
    expect(bodySection.querySelector("iframe")).toBeInTheDocument();
    const toggleAttBtn = within(attSection).getByTestId("webmail-toggle-attachments-btn");
    expect(toggleAttBtn).toHaveAttribute("aria-expanded", "false");
    expect(within(attSection).getByText("Anexos (1)")).toBeInTheDocument();
    expect(within(attSection).queryByTestId("webmail-attachments-list")).toBeNull();
    fireEvent.click(toggleAttBtn);
    expect(toggleAttBtn).toHaveAttribute("aria-expanded", "true");
    expect(within(attSection).getByText("minuta.pdf")).toBeInTheDocument();
    fireEvent.click(toggleAttBtn);
    expect(within(attSection).queryByTestId("webmail-attachments-list")).toBeNull();

    // Atalho discreto ao lado da Pessoa vinculada
    expect(screen.getByTestId("webmail-contact-history-btn")).toBeInTheDocument();

    // Recolhido por padrão: exibe Para: resumido e NÃO exibe Cc:
    expect(within(addrSection).getByTestId("webmail-addresses-summary")).toHaveTextContent(
      /Mauricio <usuario@example\.com>/
    );
    expect(within(addrSection).queryByTestId("webmail-addresses-details")).toBeNull();
    expect(within(addrSection).queryByText(/juridico@cliente\.com/)).toBeNull();

    // Expandir endereços revela Cc: mantendo iframe do corpo visível intacto
    fireEvent.click(screen.getByTestId("webmail-toggle-addresses-btn"));
    expect(within(addrSection).getByTestId("webmail-addresses-details")).toHaveTextContent(
      /juridico@cliente\.com/
    );
    expect(bodySection.querySelector("iframe")).toBeInTheDocument();

    // 3. Dropdown Responder ▾ em Portal: com Cc, "Responder a todos" está habilitado
    fireEvent.click(screen.getByTestId("webmail-reply-dropdown-trigger"));
    const menuWithCc = screen.getByTestId("webmail-reply-dropdown-menu");
    expect(menuWithCc.parentElement).toBe(document.body);
    const replyAllEnabled = within(menuWithCc).getByRole("menuitem", {
      name: "Responder a todos",
    });
    expect(replyAllEnabled).not.toBeDisabled();
    fireEvent.click(replyAllEnabled);
    expect(onReplyAction).toHaveBeenCalledWith(
      "reply_all",
      expect.objectContaining({ id: "msg-multi" })
    );

    // 4. Troca de mensagem ativa pelo card compacto da 1ª mensagem (destinatário único sem Cc)
    fireEvent.click(screen.getByTestId("webmail-message-card-msg-single"));
    expect(
      screen.getByTestId("webmail-body-section").querySelector("iframe")?.getAttribute("srcdoc")
    ).toContain("Primeira mensagem individual");

    // 5. Na mensagem com 1 destinatário e sem Cc, Responder a todos aparece desabilitado e Responder atua sobre msg-single
    fireEvent.click(screen.getByTestId("webmail-reply-dropdown-trigger"));
    const menuSingle = screen.getByTestId("webmail-reply-dropdown-menu");
    const replyAllDisabled = within(menuSingle).getByRole("menuitem", {
      name: "Responder a todos",
    });
    expect(replyAllDisabled).toBeDisabled();
    fireEvent.click(within(menuSingle).getByRole("menuitem", { name: "Responder" }));
    expect(onReplyAction).toHaveBeenCalledWith(
      "reply",
      expect.objectContaining({ id: "msg-single" })
    );
  });

  it("exibe atalho de histórico ao lado da Pessoa vinculada e navega para /mail/contatos/<slug>", () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const onNavigate = vi.fn();
    render(
      <QueryClientProvider client={qc}>
        <WebmailReadingPane
          loading={false}
          onReplyAction={vi.fn()}
          onMessageAction={vi.fn()}
          onDownloadAttachment={vi.fn()}
          onSaveAttachmentToStorage={vi.fn(async () => null)}
          onOpenPersonModal={vi.fn()}
          onNavigate={onNavigate}
          thread={{
            thread_id: "th-hist",
            account_id: "acc-pessoal",
            account_email: "usuario@example.com",
            subject: "Proposta",
            messages: [
              {
                id: "m-hist",
                thread_id: "th-hist",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                subject: "Proposta",
                from_addresses: [{ name: "Joana", email: "joana@empresa.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                cc_addresses: [],
                bcc_addresses: [],
                reply_to_addresses: [],
                received_at: "2026-11-20T18:00:00Z",
                sent_at: "2026-11-20T18:00:00Z",
                is_unread: false,
                is_starred: false,
                is_draft: false,
                mailbox_ids: ["mb-inbox"],
                html_body: "<p>Corpo</p>",
                text_body: "Corpo",
                attachments: [],
                message_id_header: [],
                references: [],
                sender_person_id: "pes-joana",
                sender_person_name: "Joana Silva",
                sender_person_slug: "joana-silva",
              },
            ],
          }}
        />
      </QueryClientProvider>
    );

    const historyBtn = screen.getByTestId("webmail-contact-history-btn");
    fireEvent.click(historyBtn);
    expect(onNavigate).toHaveBeenCalledWith("/mail/contatos/joana-silva");
  });

  it("registra webmail_contacts no App E-mail e renderiza /mail/contatos e /mail/contatos/<slug>", async () => {
    const emailFeatures = getRegisteredFeatures();
    const contactsFeat = emailFeatures.find((f) => f.id === "webmail_contacts");
    expect(contactsFeat).toBeDefined();
    expect(contactsFeat?.slug).toBe("contatos");
    expect(contactsFeat?.sidebarSection).toBe("Organização");

    const requestedUrls: string[] = [];
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string, config?: unknown) => {
      requestedUrls.push(
        `${url}${config && typeof config === "object" && "params" in config ? `?${JSON.stringify((config as { params: unknown }).params)}` : ""}`
      );
      if (url.endsWith("/webmail/state")) {
        return {
          data: {
            configured: true,
            total_unread: 0,
            personal_accounts: [
              {
                id: "acc-pessoal",
                workspace_id: "ws-mail-1",
                domain_id: null,
                email_address: "usuario@example.com",
                display_name: "Mauricio",
                stalwart_account_id: "p1",
                account_type: "personal",
                owner_user_id: "u-owner",
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 0,
                session_state: null,
                effective_signature: null,
                members: [],
              },
            ],
            shared_accounts: [
              {
                id: "acc-shared",
                workspace_id: "ws-mail-1",
                domain_id: null,
                email_address: "comercial@redepronta.com",
                display_name: "Comercial",
                stalwart_account_id: "s1",
                account_type: "shared",
                owner_user_id: null,
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 0,
                session_state: null,
                effective_signature: null,
                members: [],
              },
            ],
            accounts: [
              {
                id: "acc-pessoal",
                workspace_id: "ws-mail-1",
                domain_id: null,
                email_address: "usuario@example.com",
                display_name: "Mauricio",
                stalwart_account_id: "p1",
                account_type: "personal",
                owner_user_id: "u-owner",
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 0,
                session_state: null,
                effective_signature: null,
                members: [],
              },
              {
                id: "acc-shared",
                workspace_id: "ws-mail-1",
                domain_id: null,
                email_address: "comercial@redepronta.com",
                display_name: "Comercial",
                stalwart_account_id: "s1",
                account_type: "shared",
                owner_user_id: null,
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 0,
                session_state: null,
                effective_signature: null,
                members: [],
              },
            ],
            custom_mailboxes: [],
          },
        };
      }
      if (url.endsWith("/webmail/contacts")) {
        return {
          data: {
            items: [
              {
                id: "pes-joana",
                slug: "joana-silva",
                name: "Joana Silva",
                profile_name: "Joana",
                person_type: "PF",
                email: "joana@empresa.com",
                mobile_phone: "34999990001",
                whatsapp_phone: null,
                city: "Uberlândia",
                state: "MG",
                status: "active",
              },
            ],
            total: 1,
            limit: 25,
            offset: 0,
          },
        };
      }
      if (url.endsWith("/webmail/contacts/joana-silva")) {
        return {
          data: {
            id: "pes-joana",
            slug: "joana-silva",
            name: "Joana Silva",
            profile_name: "Joana",
            person_type: "PF",
            email: "joana@empresa.com",
            mobile_phone: "34999990001",
            whatsapp_phone: null,
            city: "Uberlândia",
            state: "MG",
            status: "active",
          },
        };
      }
      if (url.endsWith("/webmail/contacts/joana-silva/threads")) {
        return {
          data: {
            items: [
              {
                thread_id: "th-spam-1",
                latest_email_id: "em-spam-1",
                account_id: "acc-shared",
                account_email: "comercial@redepronta.com",
                account_display_name: "Comercial",
                subject: "Mensagem no Spam",
                preview: "Conteúdo no spam",
                from_addresses: [{ name: "Joana", email: "joana@empresa.com" }],
                to_addresses: [{ name: "Comercial", email: "comercial@redepronta.com" }],
                received_at: "2026-11-20T18:00:00Z",
                sent_at: "2026-11-20T18:00:00Z",
                is_unread: false,
                is_starred: false,
                has_attachment: false,
                message_count: 1,
                mailbox_ids: ["mb-spam"],
                folder_roles: ["junk"],
                sender_person_id: "pes-joana",
                sender_person_name: "Joana Silva",
                sender_person_slug: "joana-silva",
              },
            ],
            total: 1,
            has_more: false,
          },
        };
      }
      if (url.includes("/webmail/threads/acc-shared/th-spam-1")) {
        return {
          data: {
            thread_id: "th-spam-1",
            account_id: "acc-shared",
            account_email: "comercial@redepronta.com",
            subject: "Mensagem no Spam",
            messages: [
              {
                id: "em-spam-1",
                thread_id: "th-spam-1",
                account_id: "acc-shared",
                account_email: "comercial@redepronta.com",
                subject: "Mensagem no Spam",
                from_addresses: [{ name: "Joana", email: "joana@empresa.com" }],
                to_addresses: [{ name: "Comercial", email: "comercial@redepronta.com" }],
                cc_addresses: [],
                bcc_addresses: [],
                reply_to_addresses: [],
                received_at: "2026-11-20T18:00:00Z",
                sent_at: "2026-11-20T18:00:00Z",
                is_unread: false,
                is_starred: false,
                is_draft: false,
                mailbox_ids: ["mb-spam"],
                html_body: "<p>Corpo no spam</p>",
                text_body: "Corpo no spam",
                attachments: [],
                message_id_header: [],
                references: [],
                sender_person_id: "pes-joana",
                sender_person_name: "Joana Silva",
                sender_person_slug: "joana-silva",
              },
            ],
          },
        };
      }
      return { data: {} };
    });

    window.history.replaceState(null, "", "/mail/contatos");
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByTestId("webmail-contacts-section")).toBeInTheDocument();
      expect(screen.getByText("Joana Silva")).toBeInTheDocument();
      expect(screen.getByText("joana@empresa.com")).toBeInTheDocument();
    });

    // Clicar no contato navega para /mail/contatos/joana-silva
    fireEvent.click(screen.getByText("Joana Silva"));

    await waitFor(() => {
      expect(screen.getByTestId("webmail-contact-history-root")).toBeInTheDocument();
      expect(screen.getByText("Mensagem no Spam")).toBeInTheDocument();
      expect(screen.getByText("Spam")).toBeInTheDocument();
    });

    // Abas Todos / Recebidos / Enviados disparam direction na API
    fireEvent.click(screen.getByTestId("contact-history-tab-sent"));
    await waitFor(() => {
      expect(requestedUrls.some((u) => u.includes('"direction":"sent"'))).toBe(true);
    });
  });
});

describe("Paginador de mensagens (setas laterais e atalhos ←/→)", () => {
  beforeEach(() => {
    window.localStorage.setItem(STORAGE_WEBMAIL_VIEW_MODE_KEY, "classic");
  });

  afterEach(() => {
    cleanup();
    window.localStorage.clear();
  });

  function makeSummary(opts: {
    threadId: string;
    subject: string;
    senderName: string;
    senderEmail: string;
    isUnread?: boolean;
    accountId?: string;
    receivedAt?: string;
  }) {
    const accId = opts.accountId || "acc-pessoal";
    return {
      thread_id: opts.threadId,
      latest_email_id: `em-${opts.threadId}-latest`,
      account_id: accId,
      account_email: "usuario@example.com",
      account_display_name: "Mauricio",
      subject: opts.subject,
      preview: `Preview ${opts.subject}`,
      from_addresses: [{ name: opts.senderName, email: opts.senderEmail }],
      to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
      received_at: opts.receivedAt || "2026-11-20T15:00:00Z",
      sent_at: opts.receivedAt || "2026-11-20T15:00:00Z",
      is_unread: opts.isUnread ?? false,
      is_starred: false,
      has_attachment: false,
      message_count: 1,
      mailbox_ids: ["mb-inbox"],
      folder_roles: ["inbox"],
      sender_person_id: null,
      sender_person_name: null,
    };
  }

  function makeMessage(opts: {
    id: string;
    threadId: string;
    subject: string;
    senderName: string;
    senderEmail: string;
    body: string;
    receivedAt: string;
    accountId?: string;
  }) {
    return {
      id: opts.id,
      thread_id: opts.threadId,
      account_id: opts.accountId || "acc-pessoal",
      account_email: "usuario@example.com",
      subject: opts.subject,
      from_addresses: [{ name: opts.senderName, email: opts.senderEmail }],
      to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
      cc_addresses: [],
      bcc_addresses: [],
      reply_to_addresses: [],
      received_at: opts.receivedAt,
      sent_at: opts.receivedAt,
      is_unread: false,
      is_starred: false,
      is_draft: false,
      mailbox_ids: ["mb-inbox"],
      html_body: `<p>${opts.body}</p>`,
      text_body: opts.body,
      attachments: [],
      message_id_header: [`<${opts.id}@redepronta.com>`],
      references: [],
      sender_person_id: null,
      sender_person_name: null,
    };
  }

  function setupMockServer(opts?: {
    initialThreads?: ReturnType<typeof makeSummary>[];
    secondPageThreads?: ReturnType<typeof makeSummary>[];
    threadDetails?: Record<string, ReturnType<typeof makeMessage>[]>;
  }) {
    let currentThreads = opts?.initialThreads || [
      makeSummary({
        threadId: "th-1",
        subject: "Conversa Um",
        senderName: "Alice",
        senderEmail: "alice@ex.com",
        isUnread: false,
        receivedAt: "2026-11-20T18:00:00Z",
      }),
      makeSummary({
        threadId: "th-2",
        subject: "Conversa Dois",
        senderName: "Bruno",
        senderEmail: "bruno@ex.com",
        isUnread: true,
        receivedAt: "2026-11-20T17:00:00Z",
      }),
      makeSummary({
        threadId: "th-3",
        subject: "Conversa Tres",
        senderName: "Carla",
        senderEmail: "carla@ex.com",
        isUnread: false,
        receivedAt: "2026-11-20T16:00:00Z",
      }),
    ];

    const detailsMap: Record<string, ReturnType<typeof makeMessage>[]> =
      opts?.threadDetails || {
        "th-1": [
          makeMessage({
            id: "em-1a",
            threadId: "th-1",
            subject: "Conversa Um",
            senderName: "Alice",
            senderEmail: "alice@ex.com",
            body: "Msg 1a antiga",
            receivedAt: "2026-11-20T17:50:00Z",
          }),
          makeMessage({
            id: "em-1b",
            threadId: "th-1",
            subject: "Conversa Um",
            senderName: "Alice",
            senderEmail: "alice@ex.com",
            body: "Msg 1b recente",
            receivedAt: "2026-11-20T18:00:00Z",
          }),
        ],
        "th-2": [
          makeMessage({
            id: "em-2a",
            threadId: "th-2",
            subject: "Conversa Dois",
            senderName: "Bruno",
            senderEmail: "bruno@ex.com",
            body: "Msg 2a",
            receivedAt: "2026-11-20T17:00:00Z",
          }),
        ],
        "th-3": [
          makeMessage({
            id: "em-3a",
            threadId: "th-3",
            subject: "Conversa Tres",
            senderName: "Carla",
            senderEmail: "carla@ex.com",
            body: "Msg 3a",
            receivedAt: "2026-11-20T16:00:00Z",
          }),
        ],
      };

    const requestedLimits: number[] = [];
    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string, config?: unknown) => {
      if (url.endsWith("/webmail/state")) {
        return {
          data: {
            configured: true,
            total_unread: 1,
            personal_unread: 1,
            shared_unread: 0,
            folder_unreads: { inbox: 1 },
            personal_accounts: [
              {
                id: "acc-pessoal",
                workspace_id: "ws-mail-1",
                domain_id: "dom-1",
                email_address: "usuario@example.com",
                display_name: "Mauricio",
                stalwart_account_id: "p1",
                account_type: "personal",
                owner_user_id: "u-owner",
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 1,
                session_state: "s1",
                effective_signature: null,
                members: [],
              },
            ],
            shared_accounts: [],
            accounts: [
              {
                id: "acc-pessoal",
                workspace_id: "ws-mail-1",
                domain_id: "dom-1",
                email_address: "usuario@example.com",
                display_name: "Mauricio",
                stalwart_account_id: "p1",
                account_type: "personal",
                owner_user_id: "u-owner",
                person_id: null,
                aliases: [],
                quota_bytes: 0,
                used_quota_bytes: 0,
                is_active: true,
                can_send: true,
                can_manage: true,
                unread_count: 1,
                session_state: "s1",
                effective_signature: null,
                members: [],
              },
            ],
            custom_mailboxes: [],
            personal_smtp: {
              is_configured: true,
              is_enabled: true,
              from_email: "usuario@example.com",
              from_name: "Mauricio",
              smtp_host: "mail.redepronta.com",
              smtp_port: 465,
              security: "ssl",
              smtp_username: "usuario@example.com",
              last_tested_at: null,
              last_test_status: null,
              last_test_error: null,
            },
          },
        } as never;
      }

      if (url.endsWith("/webmail/contacts/joana-silva")) {
        return {
          data: {
            id: "pes-joana",
            slug: "joana-silva",
            name: "Joana Silva",
            profile_name: "Joana",
            person_type: "PF",
            email: "joana@empresa.com",
            mobile_phone: null,
            whatsapp_phone: null,
            city: null,
            state: null,
            status: "active",
          },
        } as never;
      }

      if (url.endsWith("/webmail/contacts/joana-silva/threads")) {
        return {
          data: {
            items: currentThreads,
            total: currentThreads.length,
            has_more: false,
          },
        } as never;
      }

      if (url.includes("/webmail/threads/")) {
        const parts = url.split("/");
        const threadId = parts[parts.length - 1];
        const msgs = detailsMap[threadId] || [];
        return {
          data: {
            thread_id: threadId,
            account_id: "acc-pessoal",
            account_email: "usuario@example.com",
            subject: msgs[0]?.subject || threadId,
            messages: msgs,
          },
        } as never;
      }

      if (url.includes("/webmail/threads")) {
        const reqLimit = Number(
          (config as { params?: { limit?: number } })?.params?.limit || 35
        );
        requestedLimits.push(reqLimit);
        const hasMore = Boolean(opts?.secondPageThreads?.length) && reqLimit <= 35;
        const items =
          reqLimit > 35 && opts?.secondPageThreads
            ? [...currentThreads, ...opts.secondPageThreads]
            : currentThreads;
        return {
          data: {
            items,
            total: items.length + (hasMore ? 1 : 0),
            has_more: hasMore,
          },
        } as never;
      }

      return { data: [] } as never;
    });

    const postSpy = vi
      .spyOn(AXIOS_INSTANCE, "post")
      .mockImplementation(async (_url: string, body?: unknown) => {
        const payload = body as { action?: string; targets?: { email_ids?: string[] }[] };
        if (
          payload?.action === "archive" ||
          payload?.action === "trash" ||
          payload?.action === "spam"
        ) {
          const targetIds = new Set(payload.targets?.flatMap((t) => t.email_ids || []) || []);
          currentThreads = currentThreads.filter((t) => {
            const msgs = detailsMap[t.thread_id] || [];
            return !msgs.some((m) => targetIds.has(m.id)) && !targetIds.has(t.latest_email_id);
          });
        }
        return { data: { updated_count: 1, action: payload?.action || "ok" } } as never;
      });

    return { getSpy, postSpy, requestedLimits };
  }

  function renderWebmailAt(path = "/mail/inbox") {
    window.history.replaceState(null, "", path);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={qc}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );
  }

  it("navega continuamente dentro da thread e entre conversas com setas laterais e atalhos ←/→ mantendo simetria e marcando como lida", async () => {
    const { postSpy } = setupMockServer();
    renderWebmailAt("/mail/inbox");

    await waitFor(() => {
      expect(screen.getByText("Conversa Um")).toBeInTheDocument();
    });

    // Abre a 1ª conversa (2 mensagens: em-1a antiga, em-1b recente)
    fireEvent.click(screen.getByText("Conversa Um"));

    // Inicia na mensagem mais recente (em-1b), sem seta anterior porque está no topo absoluto
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-1b")).toHaveAttribute(
        "class",
        expect.stringContaining("min-h-[420px]")
      );
      expect(screen.queryByTestId("webmail-nav-prev-btn")).not.toBeInTheDocument();
      expect(screen.getByTestId("webmail-nav-next-btn")).toBeInTheDocument();
    });

    // → vai para a mensagem mais antiga dentro da mesma thread (em-1a)
    fireEvent.keyDown(window, { key: "ArrowRight" });
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-1a")).toHaveAttribute(
        "class",
        expect.stringContaining("min-h-[420px]")
      );
      expect(screen.getByTestId("webmail-nav-prev-btn")).toBeInTheDocument();
    });

    // → na ponta da thread avança para Conversa Dois (não lida) e marca como lida
    fireEvent.click(screen.getByTestId("webmail-nav-next-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-2a")).toBeInTheDocument();
    });
    expect(postSpy).toHaveBeenCalledWith(
      expect.stringContaining("/webmail/messages/actions"),
      expect.objectContaining({
        action: "mark_read",
        targets: [{ account_id: "acc-pessoal", email_ids: ["em-th-2-latest"] }],
      })
    );

    // ← volta para Conversa Um abrindo na mensagem mais antiga (em-1a — simetria exata)
    fireEvent.keyDown(window, { key: "ArrowLeft" });
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-1a")).toHaveAttribute(
        "class",
        expect.stringContaining("min-h-[420px]")
      );
    });

    // ← novamente retorna para a mais recente da Conversa Um (em-1b)
    fireEvent.click(screen.getByTestId("webmail-nav-prev-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-1b")).toHaveAttribute(
        "class",
        expect.stringContaining("min-h-[420px]")
      );
      expect(screen.queryByTestId("webmail-nav-prev-btn")).not.toBeInTheDocument();
    });
  });

  it("oculta a seta direita na última mensagem absoluta quando has_more é false", async () => {
    setupMockServer();
    renderWebmailAt("/mail/inbox");

    await waitFor(() => {
      expect(screen.getByText("Conversa Tres")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Conversa Tres"));
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-3a")).toBeInTheDocument();
      expect(screen.getByTestId("webmail-nav-prev-btn")).toBeInTheDocument();
      expect(screen.queryByTestId("webmail-nav-next-btn")).not.toBeInTheDocument();
    });
  });

  it("carrega automaticamente o próximo lote quando has_more é true ao avançar da última conversa carregada", async () => {
    const page2Summary = makeSummary({
      threadId: "th-4",
      subject: "Conversa Quatro Lote 2",
      senderName: "Daniel",
      senderEmail: "daniel@ex.com",
      isUnread: true,
      receivedAt: "2026-11-20T15:00:00Z",
    });
    const { requestedLimits } = setupMockServer({
      secondPageThreads: [page2Summary],
      threadDetails: {
        "th-1": [
          makeMessage({
            id: "em-1b",
            threadId: "th-1",
            subject: "Conversa Um",
            senderName: "Alice",
            senderEmail: "alice@ex.com",
            body: "Msg 1b",
            receivedAt: "2026-11-20T18:00:00Z",
          }),
        ],
        "th-2": [
          makeMessage({
            id: "em-2a",
            threadId: "th-2",
            subject: "Conversa Dois",
            senderName: "Bruno",
            senderEmail: "bruno@ex.com",
            body: "Msg 2a",
            receivedAt: "2026-11-20T17:00:00Z",
          }),
        ],
        "th-3": [
          makeMessage({
            id: "em-3a",
            threadId: "th-3",
            subject: "Conversa Tres",
            senderName: "Carla",
            senderEmail: "carla@ex.com",
            body: "Msg 3a",
            receivedAt: "2026-11-20T16:00:00Z",
          }),
        ],
        "th-4": [
          makeMessage({
            id: "em-4a",
            threadId: "th-4",
            subject: "Conversa Quatro Lote 2",
            senderName: "Daniel",
            senderEmail: "daniel@ex.com",
            body: "Msg 4a lote 2",
            receivedAt: "2026-11-20T15:00:00Z",
          }),
        ],
      },
    });

    renderWebmailAt("/mail/inbox");
    await waitFor(() => {
      expect(screen.getByText("Conversa Tres")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Conversa Tres"));
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-3a")).toBeInTheDocument();
      expect(screen.getByTestId("webmail-nav-next-btn")).toBeInTheDocument();
    });

    fireEvent.keyDown(window, { key: "ArrowRight" });
    await waitFor(() => {
      expect(requestedLimits).toContain(70);
      expect(screen.getByTestId("webmail-message-card-em-4a")).toBeInTheDocument();
    });
  });

  it("ignora atalhos ←/→ quando o foco está no campo de busca, com tecla modificadora ou com o compositor aberto", async () => {
    setupMockServer();
    renderWebmailAt("/mail/inbox");

    await waitFor(() => {
      expect(screen.getByText("Conversa Um")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Conversa Um"));
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-1b")).toBeInTheDocument();
    });

    // Foco em input de busca
    const searchInput = screen.getByPlaceholderText("Buscar assunto, remetente ou texto...");
    fireEvent.keyDown(searchInput, { key: "ArrowRight" });
    expect(screen.getByTestId("webmail-message-card-em-1b")).toHaveAttribute(
      "class",
      expect.stringContaining("min-h-[420px]")
    );

    // Tecla modificadora (Alt+ArrowRight)
    fireEvent.keyDown(window, { key: "ArrowRight", altKey: true });
    expect(screen.getByTestId("webmail-message-card-em-1b")).toHaveAttribute(
      "class",
      expect.stringContaining("min-h-[420px]")
    );

    // Compositor aberto desabilita atalhos
    fireEvent.click(screen.getByRole("button", { name: /Escrever/i }));
    await waitFor(() => {
      expect(screen.getByText("Nova mensagem")).toBeInTheDocument();
    });
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(screen.getByTestId("webmail-message-card-em-1b")).toHaveAttribute(
      "class",
      expect.stringContaining("min-h-[420px]")
    );
  });

  it("avança automaticamente para a próxima conversa ao Arquivar ou mover para Lixeira", async () => {
    setupMockServer();
    renderWebmailAt("/mail/inbox");

    await waitFor(() => {
      expect(screen.getByText("Conversa Um")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Conversa Um"));
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-1b")).toBeInTheDocument();
    });

    // Arquivar Conversa Um deve abrir Conversa Dois
    fireEvent.click(screen.getByTitle("Arquivar conversa"));
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-2a")).toBeInTheDocument();
    });

    // Mover Conversa Dois para Lixeira deve abrir Conversa Tres
    fireEvent.click(screen.getByTitle("Mover para Lixeira"));
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-3a")).toBeInTheDocument();
    });
  });

  it("funciona com setas laterais e teclado no Histórico de Contato (/mail/contatos/:slug)", async () => {
    setupMockServer();
    renderWebmailAt("/mail/contatos/joana-silva");

    await waitFor(() => {
      expect(screen.getByTestId("webmail-contact-history-root")).toBeInTheDocument();
      expect(screen.getByText("Conversa Dois")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Conversa Dois"));
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-2a")).toBeInTheDocument();
      expect(screen.getByTestId("webmail-nav-prev-btn")).toBeInTheDocument();
      expect(screen.getByTestId("webmail-nav-next-btn")).toBeInTheDocument();
    });

    fireEvent.keyDown(window, { key: "ArrowRight" });
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-3a")).toBeInTheDocument();
      expect(screen.queryByTestId("webmail-nav-next-btn")).not.toBeInTheDocument();
    });

    fireEvent.click(screen.getByTestId("webmail-nav-prev-btn"));
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-2a")).toBeInTheDocument();
    });
  });
});

describe("C84-BRW — Modo Fórum / Tópico no Webmail (/mail)", () => {
  afterEach(() => {
    cleanup();
    window.localStorage.clear();
    vi.restoreAllMocks();
  });

  it("emailForumParser: limpa prefixos do assunto, extrai participantes, calcula Reply-All inteligente e separa citações com sanitização anti-XSS/CSS", () => {
    expect(cleanTopicSubject("Re: RES: Enc: Fwd: Proposta 2027")).toBe("Proposta 2027");
    expect(cleanTopicSubject("Re:   ")).toBe("(Sem assunto)");
    expect(cleanTopicSubject(null)).toBe("(Sem assunto)");

    // Gmail quote + <style> + <script> + onerror + link sem rel
    const gmailResult = splitEmailFreshAndQuoted(
      `<style>body { background: red !important; }</style>
       <script>window.__xss = 1;</script>
       <p>Aprovado por aqui! <a href="https://softforge.redepronta.com">Ver link</a><img src="https://cdn.ex/ok.png" onerror="alert(1)" /></p>
       <div class="gmail_quote"><div>Em 26/12/2026, Ana escreveu:</div><blockquote>Texto antigo repetido</blockquote></div>`,
      ""
    );
    expect(gmailResult.hasQuoted).toBe(true);
    expect(gmailResult.freshHtml).toContain("Aprovado por aqui!");
    expect(gmailResult.freshHtml).toContain('target="_blank"');
    expect(gmailResult.freshHtml).toContain('rel="noopener noreferrer"');
    expect(gmailResult.freshHtml).not.toContain("<style");
    expect(gmailResult.freshHtml).not.toContain("<script");
    expect(gmailResult.freshHtml).not.toContain("onerror");
    expect(gmailResult.freshHtml).not.toContain("Texto antigo repetido");
    expect(gmailResult.quotedHtml).toContain("Texto antigo repetido");

    // Outlook #divRplyFwdMsg
    const outlookResult = splitEmailFreshAndQuoted(
      `<p>Segue atualização do cronograma.</p><hr /><div id="divRplyFwdMsg">De: Carlos<br/>Enviada em: 26/12/2026</div><div>Histórico Outlook</div>`,
      ""
    );
    expect(outlookResult.hasQuoted).toBe(true);
    expect(outlookResult.freshHtml).toContain("Segue atualização do cronograma.");
    expect(outlookResult.freshHtml).not.toContain("Histórico Outlook");
    expect(outlookResult.quotedHtml).toContain("Histórico Outlook");

    // SoftForge blockquote "Em ... escreveu:"
    const sfQuoteResult = splitEmailFreshAndQuoted(
      `<p>Fechado, vou emitir o contrato.</p><br/><blockquote><strong>Em 26/12/2026, Bruno escreveu:</strong><br/>Pode emitir hoje?</blockquote>`,
      ""
    );
    expect(sfQuoteResult.hasQuoted).toBe(true);
    expect(sfQuoteResult.freshHtml).toContain("Fechado, vou emitir o contrato.");
    expect(sfQuoteResult.quotedHtml).toContain("Pode emitir hoje?");

    // Texto puro com "Em ... escreveu:"
    const plainResult = splitEmailFreshAndQuoted(
      "",
      "Recebido, obrigado!\n\nEm 26/12/2026 às 10:00, Joana escreveu:\n> Segue anexo."
    );
    expect(plainResult.hasQuoted).toBe(true);
    expect(plainResult.freshHtml).toContain("Recebido, obrigado!");
    expect(plainResult.quotedHtml).toContain("Segue anexo.");

    // Participantes únicos e Reply-All inteligente (excluindo o próprio e-mail)
    const msgSample = {
      id: "m-2",
      thread_id: "th-f",
      account_id: "acc-pessoal",
      account_email: "usuario@example.com",
      subject: "Re: Proposta 2027",
      from_addresses: [{ name: "Bruno", email: "bruno@cliente.com" }],
      to_addresses: [
        { name: "Mauricio", email: "usuario@example.com" },
        { name: "Ana", email: "ana@cliente.com" },
      ],
      cc_addresses: [{ name: "Jurídico", email: "juridico@cliente.com" }],
      bcc_addresses: [],
      reply_to_addresses: [],
      received_at: "2026-12-26T15:00:00Z",
      sent_at: "2026-12-26T15:00:00Z",
      is_unread: false,
      is_starred: false,
      is_draft: false,
      mailbox_ids: ["mb-inbox"],
      html_body: "<p>Ok</p>",
      text_body: "Ok",
      attachments: [],
      message_id_header: ["<m2@cliente.com>"],
      references: ["<m1@cliente.com>"],
      sender_person_id: null,
      sender_person_name: null,
    };

    const participants = extractTopicParticipants([msgSample]);
    expect(participants.map((p) => p.email)).toEqual([
      "bruno@cliente.com",
      "usuario@example.com",
      "ana@cliente.com",
      "juridico@cliente.com",
    ]);

    const targets = computeDefaultTopicReplyTargets(msgSample, ["usuario@example.com"]);
    expect(targets.recipients.map((r) => r.email)).toEqual([
      "bruno@cliente.com",
      "ana@cliente.com",
      "juridico@cliente.com",
    ]);
    expect(targets.primaryRecipient?.email).toBe("bruno@cliente.com");
    expect(targets.inReplyTo).toEqual(["<m2@cliente.com>"]);
    expect(targets.references).toEqual(["<m1@cliente.com>", "<m2@cliente.com>"]);
  });

  it("abre em Modo Tópico por padrão com todas as mensagens abertas, citação sob ···, anexos visíveis, envio inline com chips editáveis e alternância para Visão Clássica", async () => {
    window.history.replaceState(null, "", "/mail/inbox");

    const personalAcc = {
      id: "acc-pessoal",
      workspace_id: "ws-mail-1",
      domain_id: "dom-1",
      email_address: "usuario@example.com",
      display_name: "Mauricio",
      stalwart_account_id: "p1",
      account_type: "personal",
      owner_user_id: "u-owner",
      person_id: null,
      aliases: [],
      quota_bytes: 0,
      used_quota_bytes: 0,
      is_active: true,
      can_send: true,
      can_manage: true,
      unread_count: 1,
      session_state: "s1",
      effective_signature: null,
      members: [],
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/webmail/state")) {
        return {
          data: {
            configured: true,
            total_unread: 1,
            personal_unread: 1,
            shared_unread: 0,
            folder_unreads: { inbox: 1 },
            personal_accounts: [personalAcc],
            shared_accounts: [],
            accounts: [personalAcc],
            custom_mailboxes: [],
            personal_smtp: {
              is_configured: true,
              is_enabled: true,
              from_email: "usuario@example.com",
              from_name: "Mauricio",
              smtp_host: "mail.redepronta.com",
              smtp_port: 465,
              security: "ssl",
              smtp_username: "usuario@example.com",
              last_tested_at: null,
              last_test_status: null,
              last_test_error: null,
            },
          },
        } as never;
      }
      if (url.includes("/webmail/threads/acc-pessoal/th-forum-1")) {
        return {
          data: {
            thread_id: "th-forum-1",
            account_id: "acc-pessoal",
            account_email: "usuario@example.com",
            subject: "Re: ENC: Projeto Alpha",
            messages: [
              {
                id: "em-root",
                thread_id: "th-forum-1",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                subject: "Projeto Alpha",
                from_addresses: [{ name: "Ana Silva", email: "ana@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                cc_addresses: [{ name: "Carlos", email: "carlos@cliente.com" }],
                bcc_addresses: [],
                reply_to_addresses: [],
                received_at: "2026-12-26T10:00:00Z",
                sent_at: "2026-12-26T10:00:00Z",
                is_unread: false,
                is_starred: false,
                is_draft: false,
                mailbox_ids: ["mb-inbox"],
                html_body: "<p>Abertura do tópico Projeto Alpha.</p>",
                text_body: "Abertura do tópico Projeto Alpha.",
                attachments: [
                  {
                    blob_id: "b-inline",
                    part_id: "2",
                    name: "logo-inline.png",
                    content_type: "image/png",
                    size: 512,
                    cid: "logo@cliente.com",
                    is_inline: true,
                  },
                  {
                    blob_id: "b-real",
                    part_id: "3",
                    name: "escopo-alpha.pdf",
                    content_type: "application/pdf",
                    size: 4096,
                    cid: null,
                    is_inline: false,
                  },
                ],
                message_id_header: ["<root@cliente.com>"],
                references: [],
                sender_person_id: null,
                sender_person_name: null,
              },
              {
                id: "em-reply-1",
                thread_id: "th-forum-1",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                subject: "Re: Projeto Alpha",
                from_addresses: [{ name: "Carlos", email: "carlos@cliente.com" }],
                to_addresses: [
                  { name: "Mauricio", email: "usuario@example.com" },
                  { name: "Ana Silva", email: "ana@cliente.com" },
                ],
                cc_addresses: [],
                bcc_addresses: [],
                reply_to_addresses: [],
                received_at: "2026-12-26T11:30:00Z",
                sent_at: "2026-12-26T11:30:00Z",
                is_unread: false,
                is_starred: false,
                is_draft: false,
                mailbox_ids: ["mb-inbox"],
                html_body:
                  '<p>Concordo com o escopo proposto.</p><div class="gmail_quote">Em 26/12/2026, Ana escreveu:<blockquote>Abertura do tópico Projeto Alpha antiga.</blockquote></div>',
                text_body: "Concordo com o escopo proposto.",
                attachments: [],
                message_id_header: ["<reply1@cliente.com>"],
                references: ["<root@cliente.com>"],
                sender_person_id: null,
                sender_person_name: null,
              },
            ],
          },
        } as never;
      }
      if (url.includes("/webmail/threads/acc-pessoal/th-forum-2")) {
        return {
          data: {
            thread_id: "th-forum-2",
            account_id: "acc-pessoal",
            account_email: "usuario@example.com",
            subject: "Segundo Tópico",
            messages: [
              {
                id: "em-t2",
                thread_id: "th-forum-2",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                subject: "Segundo Tópico",
                from_addresses: [{ name: "Daniel", email: "daniel@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                cc_addresses: [],
                bcc_addresses: [],
                reply_to_addresses: [],
                received_at: "2026-12-26T09:00:00Z",
                sent_at: "2026-12-26T09:00:00Z",
                is_unread: false,
                is_starred: false,
                is_draft: false,
                mailbox_ids: ["mb-inbox"],
                html_body: "<p>Conteúdo do segundo tópico.</p>",
                text_body: "Conteúdo do segundo tópico.",
                attachments: [],
                message_id_header: ["<t2@cliente.com>"],
                references: [],
                sender_person_id: null,
                sender_person_name: null,
              },
            ],
          },
        } as never;
      }
      if (url.includes("/webmail/threads")) {
        return {
          data: {
            items: [
              {
                thread_id: "th-forum-1",
                latest_email_id: "em-reply-1",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                account_display_name: "Mauricio",
                subject: "Re: ENC: Projeto Alpha",
                preview: "Concordo com o escopo proposto.",
                from_addresses: [{ name: "Carlos", email: "carlos@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                received_at: "2026-12-26T11:30:00Z",
                sent_at: "2026-12-26T11:30:00Z",
                is_unread: false,
                is_starred: false,
                has_attachment: true,
                message_count: 2,
                mailbox_ids: ["mb-inbox"],
                sender_person_id: null,
                sender_person_name: null,
              },
              {
                thread_id: "th-forum-2",
                latest_email_id: "em-t2",
                account_id: "acc-pessoal",
                account_email: "usuario@example.com",
                account_display_name: "Mauricio",
                subject: "Segundo Tópico",
                preview: "Conteúdo do segundo tópico.",
                from_addresses: [{ name: "Daniel", email: "daniel@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "usuario@example.com" }],
                received_at: "2026-12-26T09:00:00Z",
                sent_at: "2026-12-26T09:00:00Z",
                is_unread: false,
                is_starred: false,
                has_attachment: false,
                message_count: 1,
                mailbox_ids: ["mb-inbox"],
                sender_person_id: null,
                sender_person_name: null,
              },
            ],
            total: 2,
            has_more: false,
          },
        } as never;
      }
      return { data: [] } as never;
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string) => {
      if (url.endsWith("/webmail/send")) {
        return {
          data: {
            email_id: "em-sent-1",
            submission_id: "sub-1",
            from_email: "usuario@example.com",
          },
        } as never;
      }
      return { data: { updated_count: 1, action: "ok" } } as never;
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const { container } = render(
      <QueryClientProvider client={qc}>
        <RouterProvider>
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Re: ENC: Projeto Alpha")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Re: ENC: Projeto Alpha"));

    // 1. Modo Tópico estilo Flarum ativo por padrão: título limpo, 100% horizontal (zero max-w-4xl), 0 iframes, ambos posts abertos
    await waitFor(() => {
      expect(screen.getByTestId("webmail-topic-timeline")).toBeInTheDocument();
    });
    expect(screen.getByTestId("webmail-topic-timeline").className).toContain("w-full");
    expect(container.querySelector(".max-w-4xl")).toBeNull();
    expect(screen.getByRole("heading", { level: 2, name: "Projeto Alpha" })).toBeInTheDocument();
    expect(screen.getByTestId("webmail-view-mode-forum")).toHaveAttribute("aria-pressed", "true");
    expect(container.querySelectorAll("iframe")).toHaveLength(0);

    const rootCard = screen.getByTestId("webmail-message-card-em-root");
    const replyCard = screen.getByTestId("webmail-message-card-em-reply-1");
    expect(rootCard).toHaveAttribute("data-forum-role", "root-post");
    expect(replyCard).toHaveAttribute("data-forum-role", "reply-post");
    expect(screen.getByTestId("webmail-post-body-em-root")).toHaveTextContent(
      "Abertura do tópico Projeto Alpha."
    );
    expect(screen.getByTestId("webmail-post-body-em-reply-1")).toHaveTextContent(
      "Concordo com o escopo proposto."
    );
    expect(screen.getByTestId("webmail-topic-participants")).toHaveTextContent("3 participantes");

    // Ações no rodapé (.Post-footer) de cada mensagem + placeholder Flarum no fim da stream (sem caixa fixa roubando altura)
    expect(screen.queryByTestId("webmail-inline-reply-box")).toBeNull();
    expect(screen.getByTestId("webmail-reply-placeholder-btn")).toBeInTheDocument();
    const rootFooter = screen.getByTestId("webmail-post-footer-em-root");
    const replyFooter = screen.getByTestId("webmail-post-footer-em-reply-1");
    expect(within(rootFooter).getByTestId("webmail-post-reply-em-root")).toBeInTheDocument();
    expect(within(rootFooter).getByTestId("webmail-post-quote-em-root")).toBeInTheDocument();
    expect(within(replyFooter).getByTestId("webmail-post-reply-em-reply-1")).toBeInTheDocument();

    // 2. Histórico citado recolhido sob ··· e expansível sob demanda
    expect(screen.queryByTestId("webmail-quoted-block-em-reply-1")).toBeNull();
    const quoteToggle = screen.getByTestId("webmail-quote-toggle-em-reply-1");
    expect(quoteToggle).toHaveTextContent("Mostrar trecho citado");
    fireEvent.click(quoteToggle);
    expect(screen.getByTestId("webmail-quoted-block-em-reply-1")).toHaveTextContent(
      "Abertura do tópico Projeto Alpha antiga."
    );
    fireEvent.click(quoteToggle);
    expect(screen.queryByTestId("webmail-quoted-block-em-reply-1")).toBeNull();

    // 3. Anexos reais diretamente visíveis no post (inline ocultado)
    const rootAtts = screen.getByTestId("webmail-post-attachments-em-root");
    expect(within(rootAtts).getByText("escopo-alpha.pdf")).toBeInTheDocument();
    expect(within(rootAtts).queryByText("logo-inline.png")).toBeNull();
    expect(within(rootAtts).getByRole("button", { name: /Baixar/i })).toBeInTheDocument();
    expect(
      within(rootAtts).getByRole("button", { name: /Guardar em Arquivos/i })
    ).toBeInTheDocument();

    // 4. Responder pelo rodapé da 1ª mensagem abre o compositor inline dentro do próprio Post #1
    fireEvent.click(within(rootFooter).getByTestId("webmail-post-reply-em-root"));
    expect(within(rootCard).getByTestId("webmail-inline-reply-box")).toHaveAttribute(
      "data-reply-anchor-id",
      "em-root"
    );

    // Clicar em Responder no rodapé da 2ª mensagem ancora o compositor inline dentro do Post #2 com Reply-All inteligente
    fireEvent.click(within(replyFooter).getByTestId("webmail-post-reply-em-reply-1"));
    const replyBoxInPost2 = within(replyCard).getByTestId("webmail-inline-reply-box");
    expect(replyBoxInPost2).toHaveAttribute("data-reply-anchor-id", "em-reply-1");
    expect(
      within(replyBoxInPost2).getByTestId("webmail-inline-recipient-chip-carlos@cliente.com")
    ).toBeInTheDocument();
    expect(
      within(replyBoxInPost2).getByTestId("webmail-inline-recipient-chip-ana@cliente.com")
    ).toBeInTheDocument();
    expect(
      within(replyBoxInPost2).queryByTestId("webmail-inline-recipient-chip-usuario@example.com")
    ).toBeNull();

    // Remove ana@cliente.com e adiciona novo@cliente.com
    fireEvent.click(within(replyBoxInPost2).getByLabelText("Remover ana@cliente.com"));
    expect(
      within(replyBoxInPost2).queryByTestId("webmail-inline-recipient-chip-ana@cliente.com")
    ).toBeNull();
    const recipInput = within(replyBoxInPost2).getByTestId("webmail-inline-recipient-input");
    fireEvent.change(recipInput, { target: { value: "novo@cliente.com" } });
    fireEvent.keyDown(recipInput, { key: "Enter" });
    expect(
      within(replyBoxInPost2).getByTestId("webmail-inline-recipient-chip-novo@cliente.com")
    ).toBeInTheDocument();

    // Atalho ←/→ não navega quando o foco está no campo de resposta inline
    const replyInput = within(replyBoxInPost2).getByTestId("webmail-inline-reply-input");
    fireEvent.change(replyInput, { target: { value: "Perfeito, iniciando execução hoje!" } });
    fireEvent.keyDown(replyInput, { key: "ArrowRight" });
    expect(screen.getByTestId("webmail-message-card-em-root")).toBeInTheDocument();

    // Envia diretamente pela caixa inline no rodapé do Post #2 e fecha após enviar
    fireEvent.click(within(replyBoxInPost2).getByTestId("webmail-inline-send-btn"));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        expect.stringContaining("/webmail/send"),
        expect.objectContaining({
          send_mode: "personal_smtp",
          account_id: "acc-pessoal",
          to: [{ email: "carlos@cliente.com", name: "Carlos" }],
          cc: [{ email: "novo@cliente.com", name: null }],
          subject: "Re: Projeto Alpha",
          in_reply_to: ["<reply1@cliente.com>"],
          references: ["<root@cliente.com>", "<reply1@cliente.com>"],
          text_body: "Perfeito, iniciando execução hoje!",
        })
      );
      expect(screen.queryByTestId("webmail-inline-reply-box")).toBeNull();
    });

    // 5. Clicar no placeholder Flarum ao final da conversa abre compositor e Expandir editor transfere para WebmailComposerDock
    fireEvent.click(screen.getByTestId("webmail-reply-placeholder-btn"));
    const bottomReplyInput = screen.getByTestId("webmail-inline-reply-input");
    fireEvent.change(bottomReplyInput, { target: { value: "Texto para expandir no editor" } });
    fireEvent.click(screen.getByTestId("webmail-inline-expand-btn"));
    const composerDock = await screen.findByTestId("webmail-composer-dock");
    expect(within(composerDock).getByText("Re: Projeto Alpha")).toBeInTheDocument();
    fireEvent.click(within(composerDock).getByLabelText("Fechar compositor"));

    // 6. Alternador para Visão Clássica persiste no localStorage e renderiza iframe tradicional
    fireEvent.click(screen.getByTestId("webmail-view-mode-classic"));
    expect(window.localStorage.getItem(STORAGE_WEBMAIL_VIEW_MODE_KEY)).toBe("classic");
    expect(container.querySelectorAll("iframe")).toHaveLength(1);

    // Volta para Modo Tópico e navega para o próximo tópico via seta →
    fireEvent.click(screen.getByTestId("webmail-view-mode-forum"));
    expect(window.localStorage.getItem(STORAGE_WEBMAIL_VIEW_MODE_KEY)).toBe("forum");
    fireEvent.keyDown(window, { key: "ArrowRight" });
    await waitFor(() => {
      expect(screen.getByTestId("webmail-message-card-em-t2")).toBeInTheDocument();
    });
  });
});
