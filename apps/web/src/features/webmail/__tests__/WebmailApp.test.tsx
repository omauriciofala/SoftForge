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
    window.history.replaceState(null, "", "/mail/inbox");
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.endsWith("/webmail/state")) {
        return {
          data: {
            configured: true,
            total_unread: 1,
            accounts: [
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
          },
        } as never;
      }
      if (url.includes("/webmail/mailboxes")) {
        return {
          data: [
            {
              id: "mb-inbox",
              account_id: "acc-1",
              account_email: "contato@uai21.com",
              name: "Inbox",
              role: "inbox",
              parent_id: null,
              total_emails: 1,
              unread_emails: 1,
              total_threads: 1,
              unread_threads: 1,
              is_system: true,
            },
          ],
        } as never;
      }
      if (url.includes("/webmail/threads/acc-1/th-1")) {
        return {
          data: {
            thread_id: "th-1",
            account_id: "acc-1",
            account_email: "contato@uai21.com",
            subject: "Contrato Novo Cliente",
            messages: [
              {
                id: "em-1",
                thread_id: "th-1",
                account_id: "acc-1",
                account_email: "contato@uai21.com",
                subject: "Contrato Novo Cliente",
                from_addresses: [{ name: "Ana Silva", email: "ana@cliente.com" }],
                to_addresses: [{ name: "Contato", email: "contato@uai21.com" }],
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
        return {
          data: {
            items: [
              {
                thread_id: "th-1",
                latest_email_id: "em-1",
                account_id: "acc-1",
                account_email: "contato@uai21.com",
                account_display_name: "Contato UAI21",
                subject: "Contrato Novo Cliente",
                preview: "Olá, segue documento.",
                from_addresses: [{ name: "Ana Silva", email: "ana@cliente.com" }],
                to_addresses: [{ name: "Contato", email: "contato@uai21.com" }],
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
  });

  it("registra App email no registry e propaga as views virtuais", () => {
    const apps = getRegisteredApps(getRegisteredFeatures());
    const emailApp = apps.find((a) => a.id === "email");
    expect(emailApp).toBeDefined();
    expect(emailApp?.slug).toBe("mail");
    expect(emailApp?.features.map((f) => f.id)).toContain("webmail");
    expect(emailApp?.features.map((f) => f.id)).toContain("webmail_starred");
    expect(emailApp?.features.map((f) => f.id)).toContain("webmail_config");
  });

  it("renderiza Split-Pane com Todas as Caixas, painel de leitura com anexo e dock de escrita", async () => {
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
      expect(screen.getByText("Todas as Caixas")).toBeInTheDocument();
      expect(screen.getByText("Contrato Novo Cliente")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByText("Contrato Novo Cliente"));
    await waitFor(() => {
      expect(screen.getByText("contrato.pdf")).toBeInTheDocument();
      expect(screen.getByText("Guardar em Arquivos")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /Escrever E-mail/i }));
    expect(screen.getByText("Nova mensagem")).toBeInTheDocument();
    fireEvent.click(screen.getByTitle("Minimizar"));
    expect(screen.getByTitle("Restaurar")).toBeInTheDocument();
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
});
