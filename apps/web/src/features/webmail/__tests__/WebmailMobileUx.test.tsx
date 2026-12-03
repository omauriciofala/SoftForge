import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MobileShell } from "@/features/dashboard/MobileShell";
import { getRegisteredApps, getRegisteredFeatures } from "@/features/registry";
import { WebmailView } from "@/features/webmail/WebmailView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-mail-mob",
  name: "Rede Pronta",
  slug: "rdp",
  owner_id: "u-owner",
  role: "owner" as const,
  created_at: "2026-11-20T10:00:00Z",
};

const mockNavigate = vi.fn();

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
  }),
}));

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u-owner", full_name: "Mauricio", email: "mauricio@redepronta.com" },
    logout: vi.fn(),
  }),
}));

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: "/mail/inbox",
    search: "",
    segments: ["mail", "inbox"],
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

describe("RBX-WLL — App E-mail Mobile-First (4 abas, seletor de pastas, leitura e composer fullscreen)", () => {
  const registeredApps = getRegisteredApps();
  const registeredFeatures = getRegisteredFeatures();
  const emailApp = registeredApps.find((a) => a.id === "email")!;
  const inboxFeat = registeredFeatures.find((f) => f.id === "webmail")!;

  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
    setViewportWidth(390);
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
                workspace_id: mockWs.id,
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
                workspace_id: mockWs.id,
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
            thread_id: "th-mob-1",
            account_id: "acc-pessoal",
            account_email: "mauricio@redepronta.com",
            subject: "Proposta Comercial Mobile",
            messages: [
              {
                id: "em-mob-1",
                thread_id: "th-mob-1",
                account_id: "acc-pessoal",
                account_email: "mauricio@redepronta.com",
                subject: "Proposta Comercial Mobile",
                from_addresses: [{ name: "Ana Silva", email: "ana@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "mauricio@redepronta.com" }],
                cc_addresses: [],
                bcc_addresses: [],
                reply_to_addresses: [],
                received_at: "2026-12-01T14:00:00Z",
                sent_at: "2026-12-01T14:00:00Z",
                is_unread: true,
                is_starred: false,
                is_draft: false,
                mailbox_ids: ["mb-inbox"],
                html_body: "<p>Segue proposta.</p>",
                text_body: "Segue proposta.",
                attachments: [],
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
                thread_id: "th-mob-1",
                latest_email_id: "em-mob-1",
                account_id: "acc-pessoal",
                account_email: "mauricio@redepronta.com",
                account_display_name: "Mauricio",
                subject: "Proposta Comercial Mobile",
                preview: "Segue proposta.",
                from_addresses: [{ name: "Ana Silva", email: "ana@cliente.com" }],
                to_addresses: [{ name: "Mauricio", email: "mauricio@redepronta.com" }],
                received_at: "2026-12-01T14:00:00Z",
                sent_at: "2026-12-01T14:00:00Z",
                is_unread: true,
                is_starred: false,
                has_attachment: false,
              },
            ],
            has_more: false,
          },
        } as never;
      }
      return { data: {} } as never;
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("exibe 4 abas no rodapé, seletor mobile de pastas, fullscreen ao ler thread e composer tela cheia", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MobileShell
          activeAppId="email"
          activeAppMeta={emailApp}
          activeFeature={inboxFeat}
          registeredApps={registeredApps}
          accessibleFeatures={registeredFeatures}
          navigate={mockNavigate}
        >
          <WebmailView />
        </MobileShell>
      </QueryClientProvider>
    );

    const nav = screen.getByTestId("mobile-bottom-nav");
    expect(nav).toHaveTextContent("Entrada");
    expect(nav).toHaveTextContent("Compartilhado");
    expect(nav).toHaveTextContent("Enviados");
    expect(nav).toHaveTextContent("Rascunhos");

    expect(screen.getByTestId("webmail-mobile-folders-bar")).toBeInTheDocument();
    const folderSelect = screen.getByLabelText("Selecionar pasta de e-mail");
    fireEvent.change(folderSelect, { target: { value: "spam" } });
    expect(mockNavigate).toHaveBeenCalledWith("/mail/spam");

    // Entrar na thread ativa modo fullscreen ocultando bottom-nav
    const subjectEl = await screen.findByText("Proposta Comercial Mobile");
    fireEvent.click(subjectEl);

    await waitFor(() => {
      expect(screen.getByLabelText("Voltar para lista de e-mails")).toBeInTheDocument();
    });
    expect(screen.queryByTestId("mobile-bottom-nav")).toBeNull();

    // Voltar reexibe lista e barra inferior
    fireEvent.click(screen.getByLabelText("Voltar para lista de e-mails"));
    await waitFor(() => {
      expect(screen.getByTestId("mobile-bottom-nav")).toBeInTheDocument();
    });

    // Abrir compositor ocupa fullscreen no mobile
    fireEvent.click(screen.getByRole("button", { name: "Escrever" }));
    const composer = await screen.findByTestId("webmail-composer-dock");
    expect(composer.className).toContain("max-md:inset-0");
    expect(composer.className).toContain("max-md:h-dvh");
  });
});
