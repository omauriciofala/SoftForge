import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { getRegisteredApps, getRegisteredFeatures } from "@/features/registry";
import { WebmailView } from "../WebmailView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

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
    user: { id: "u-owner", full_name: "Mauricio", email: "mauricio@redepronta.com" },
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
                email_address: "mauricio@redepronta.com",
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
                email_address: "mauricio@redepronta.com",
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
                account_email: "mauricio@redepronta.com",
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
              from_email: "mauricio@redepronta.com",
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
            from_email: "mauricio@redepronta.com",
            from_name: "Mauricio",
            smtp_host: "",
            smtp_port: 587,
            security: "starttls",
            smtp_username: "mauricio@redepronta.com",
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
            account_email: "mauricio@redepronta.com",
            subject: "Contrato Novo Cliente",
            messages: [
              {
                id: "em-1",
                thread_id: "th-1",
                account_id: "acc-pessoal",
                account_email: "mauricio@redepronta.com",
                subject: "Contrato Novo Cliente",
                from_addresses: [{ name: "Ana Silva", email: "ana@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "mauricio@redepronta.com" }],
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
                  reqScope === "shared" ? "contato@uai21.com" : "mauricio@redepronta.com",
                account_display_name:
                  reqScope === "shared" ? "Contato UAI21" : "Mauricio",
                subject:
                  reqScope === "shared"
                    ? "Atendimento Equipe"
                    : "Contrato Novo Cliente",
                preview: "Olá, segue documento.",
                from_addresses: [{ name: "Ana Silva", email: "ana@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "mauricio@redepronta.com" }],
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
          <WebmailView />
        </RouterProvider>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText("Contrato Novo Cliente")).toBeInTheDocument();
    });

    // Sub-sidebar redundante removida completamente do WebmailView
    expect(container.querySelector("aside")).toBeNull();
    expect(screen.getByRole("button", { name: /^Escrever$/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Configurações de E-mail/i })).toBeInTheDocument();

    fireEvent.click(screen.getByText("Contrato Novo Cliente"));
    await waitFor(() => {
      expect(screen.getByText("contrato.pdf")).toBeInTheDocument();
      expect(screen.getByText("Guardar em Arquivos")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Escrever$/i }));
    expect(screen.getByText("Nova mensagem")).toBeInTheDocument();
    expect(screen.getByText(/Configure e ative seu SMTP Pessoal/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Configurar SMTP" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Enviar" })).toBeDisabled();
    fireEvent.click(screen.getByTitle("Minimizar"));
    expect(screen.getByTitle("Restaurar")).toBeInTheDocument();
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
    expect(fromInput.value).toBe("mauricio@redepronta.com");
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
                email_address: "mauricio@redepronta.com",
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
                email_address: "mauricio@redepronta.com",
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
              from_email: "mauricio@redepronta.com",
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
            account_email: "mauricio@redepronta.com",
            subject: "Contrato com Assinatura Inline",
            messages: [
              {
                id: "em-1",
                thread_id: "th-1",
                account_id: "acc-pessoal",
                account_email: "mauricio@redepronta.com",
                subject: "Contrato com Assinatura Inline",
                from_addresses: [{ name: "Primeiro Remetente", email: "um@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "mauricio@redepronta.com" }],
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
                account_email: "mauricio@redepronta.com",
                subject: "Re: Contrato com Assinatura Inline",
                from_addresses: [{ name: "Segundo Remetente", email: "dois@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "mauricio@redepronta.com" }],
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
                account_email: "mauricio@redepronta.com",
                account_display_name: "Mauricio",
                subject: "Contrato com Assinatura Inline",
                preview: "Segunda mensagem",
                from_addresses: [{ name: "Segundo Remetente", email: "dois@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "mauricio@redepronta.com" }],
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

    // Seleciona a conversa
    fireEvent.click(screen.getByText("Contrato com Assinatura Inline"));

    await waitFor(() => {
      expect(screen.getByText("Anexos (1)")).toBeInTheDocument();
    });

    // Imagem inline ocultada dos anexos; apenas anexo real aparece
    expect(screen.getByText("contrato-assinado.pdf")).toBeInTheDocument();
    expect(screen.queryByText("assinatura.png")).toBeNull();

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
      email_address: "mauricio@redepronta.com",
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
              from_email: "mauricio@redepronta.com",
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
            account_email: "mauricio@redepronta.com",
            subject: "Oferta imperdível",
            messages: [
              {
                id: "em-spam-1",
                thread_id: "th-spam",
                account_id: "acc-pessoal",
                account_email: "mauricio@redepronta.com",
                subject: "Oferta imperdível",
                from_addresses: [{ name: "Spammer", email: "spam@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "mauricio@redepronta.com" }],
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
                account_email: "mauricio@redepronta.com",
                account_display_name: "Mauricio",
                subject: "Oferta imperdível",
                preview: "Oferta imperdível",
                from_addresses: [{ name: "Spammer", email: "spam@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "mauricio@redepronta.com" }],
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
});
