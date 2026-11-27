import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-fin-modal-1",
  name: "Workspace Financeiro Ficha",
  slug: "ws-fin-modal",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
};

const mockNavigate = vi.fn();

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
    segments: ["crm", "inbox"],
    navigate: mockNavigate,
  }),
}));

describe("KWY-PHG — Ícone Financeiro na Ficha (/crm/inbox) e Modal Financeiro", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
  });

  afterEach(() => {
    cleanup();
  });

  it("abre estado orientado quando não há Pessoa vinculada e direciona para Vincular / Criar Pessoa", async () => {
    const user = userEvent.setup();

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-unlinked-1",
              code: "CNV-UN01",
              workspace_id: mockWs.id,
              contact_id: "ct-unlinked-1",
              contact_name: "Contato Sem Pessoa",
              contact_wa_identity: "5599900001111@s.whatsapp.net",
              contact_phone: "5599900001111",
              contact_person_id: null,
              contact_person_name: null,
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: "2026-11-26T10:00:00Z",
              closed_at: null,
            },
          ],
        };
      }
      if (url.includes("/conversa/threads/th-unlinked-1/messages")) {
        return { data: [] };
      }
      if (url.includes("/conversa/contacts/ct-unlinked-1")) {
        return {
          data: {
            id: "ct-unlinked-1",
            name: "Contato Sem Pessoa",
            name_source: "perfil",
            phone: "5599900001111",
            wa_identity: "5599900001111@s.whatsapp.net",
            channel: "whatsapp",
            person_id: null,
            person_name: null,
            ficha: {},
          },
        };
      }
      return { data: [] };
    });

    render(<ConversaInboxView />);

    await user.click(
      await screen.findByRole("button", { name: /Abrir Ficha de Contato Sem Pessoa/i })
    );

    const toolbar = screen.getByRole("toolbar", { name: "Ações rápidas do contato" });
    const finBtn = within(toolbar).getByTestId("inbox-ficha-financial-btn");
    expect(screen.queryByTestId("inbox-ficha-financial-overdue-dot")).toBeNull();

    await user.click(finBtn);

    const modal = await screen.findByRole("dialog");
    expect(within(modal).getByTestId("financial-modal-unlinked-state")).toBeInTheDocument();

    await user.click(within(modal).getByTestId("financial-modal-link-person-btn"));

    await waitFor(() => {
      expect(screen.getByText("Editar Contato & Vínculo com Pessoa")).toBeInTheDocument();
    });
  });

  it("exibe indicador de vencidos, lista títulos, cria/baixa título, gerencia PIX 1:N e insere no composer sem enviar", async () => {
    const user = userEvent.setup();

    let entriesState = [
      {
        id: "ent-1",
        code: "CR-202611-1001",
        entry_type: "receivable",
        description: "Mensalidade Novembro",
        due_date: "2026-11-10",
        original_amount: 250.0,
        paid_amount: 0.0,
        balance_amount: 250.0,
        status: "pending",
        is_overdue: true,
        account_id: "acc-fin-1",
      },
    ];

    let pixAccountsState = [
      {
        id: "pfa-1",
        workspace_id: mockWs.id,
        person_id: "person-fin-1",
        label: "PIX Principal",
        pix_key_type: "cnpj",
        pix_key: "12345678000199",
        bank_code: null,
        bank_name: null,
        agency: null,
        account_number: null,
        account_type: null,
        holder_name: "Empresa Teste Ltda",
        holder_document: null,
        is_default: true,
        notes: null,
        created_at: "2026-11-26T10:00:00Z",
        updated_at: "2026-11-26T10:00:00Z",
      },
    ];

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-fin-1",
              code: "CNV-FN01",
              workspace_id: mockWs.id,
              contact_id: "ct-fin-1",
              contact_name: "Empresa Teste",
              contact_wa_identity: "5599988887777@s.whatsapp.net",
              contact_phone: "5599988887777",
              contact_person_id: "person-fin-1",
              contact_person_name: "Empresa Teste Ltda",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: "2026-11-26T10:00:00Z",
              closed_at: null,
            },
          ],
        };
      }
      if (url.includes("/conversa/threads/th-fin-1/messages")) {
        return { data: [] };
      }
      if (url.includes("/conversa/contacts/ct-fin-1")) {
        return {
          data: {
            id: "ct-fin-1",
            name: "Empresa Teste",
            name_source: "manual",
            phone: "5599988887777",
            wa_identity: "5599988887777@s.whatsapp.net",
            channel: "whatsapp",
            person_id: "person-fin-1",
            person_name: "Empresa Teste Ltda",
            ficha: {},
          },
        };
      }
      if (url.includes("/financas/person/person-fin-1/overview")) {
        const overdueEntries = entriesState.filter((e) => e.is_overdue && e.status !== "paid");
        return {
          data: {
            person_id: "person-fin-1",
            party_id: "party-1",
            party_name: "Empresa Teste Ltda",
            kpis: {
              open_receivable: entriesState
                .filter((e) => e.status !== "paid" && e.entry_type === "receivable")
                .reduce((acc, e) => acc + e.balance_amount, 0),
              open_payable: 0,
              overdue_count: overdueEntries.length,
              overdue_amount: overdueEntries.reduce((acc, e) => acc + e.balance_amount, 0),
              paid_total: entriesState
                .filter((e) => e.status === "paid")
                .reduce((acc, e) => acc + e.paid_amount, 0),
              total_count: entriesState.length,
            },
            entries: url.includes("summary_only=true") ? [] : entriesState,
            deps: url.includes("summary_only=true")
              ? {}
              : {
                  accounts: [{ id: "acc-fin-1", name: "Caixa Geral", is_default: true }],
                  categories: [
                    { id: "cat-1", code: "1.01", name: "Vendas", category_type: "income" },
                  ],
                  cost_centers: [],
                  payment_methods: [{ id: "pm-1", name: "PIX" }],
                },
          },
        };
      }
      if (url.includes("/pessoas/items/person-fin-1/financial-accounts")) {
        return { data: pixAccountsState };
      }
      return { data: [] };
    });

    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (url: string, body: any) => {
      if (url.includes("/financas/person/person-fin-1/entries")) {
        entriesState = [
          ...entriesState,
          {
            id: "ent-2",
            code: "CR-202611-1002",
            entry_type: body.entry_type,
            description: body.description,
            due_date: body.due_date,
            original_amount: body.original_amount,
            paid_amount: 0,
            balance_amount: body.original_amount,
            status: "pending",
            is_overdue: false,
            account_id: "acc-fin-1",
          },
        ];
        return { data: { status: "ok", id: "ent-2" } };
      }
      if (url.includes("/financas/entries/ent-1/settlements")) {
        entriesState = entriesState.map((e) =>
          e.id === "ent-1"
            ? { ...e, paid_amount: 250, balance_amount: 0, status: "paid", is_overdue: false }
            : e
        );
        return { data: { status: "ok" } };
      }
      if (url.includes("/pessoas/items/person-fin-1/financial-accounts")) {
        const created = {
          id: "pfa-2",
          workspace_id: mockWs.id,
          person_id: "person-fin-1",
          label: body.label || "Banco Secundário",
          pix_key_type: body.pix_key_type || null,
          pix_key: body.pix_key || null,
          bank_code: body.bank_code || null,
          bank_name: body.bank_name || null,
          agency: body.agency || null,
          account_number: body.account_number || null,
          account_type: body.account_type || null,
          holder_name: body.holder_name || null,
          holder_document: body.holder_document || null,
          is_default: Boolean(body.is_default),
          notes: body.notes || null,
          created_at: "2026-11-26T10:05:00Z",
          updated_at: "2026-11-26T10:05:00Z",
        };
        pixAccountsState = [...pixAccountsState, created];
        return { data: created };
      }
      return { data: {} };
    });

    render(<ConversaInboxView />);

    await user.click(
      await screen.findByRole("button", { name: /Abrir Ficha de Empresa Teste/i })
    );

    const toolbar = screen.getByRole("toolbar", { name: "Ações rápidas do contato" });
    const finBtn = within(toolbar).getByTestId("inbox-ficha-financial-btn");
    expect(await within(finBtn).findByTestId("inbox-ficha-financial-overdue-dot")).toBeInTheDocument();

    await user.click(finBtn);

    const modal = await screen.findByRole("dialog");
    expect(await within(modal).findByText("Mensalidade Novembro")).toBeInTheDocument();

    // Criar novo título
    await user.click(within(modal).getByTestId("financial-modal-new-entry-btn"));
    const newForm = within(modal).getByTestId("financial-modal-new-entry-form");
    await user.type(within(newForm).getByPlaceholderText(/Mensalidade, Serviço avulso/i), "Taxa Instalação");
    await user.type(within(newForm).getByPlaceholderText("0,00"), "180");
    await user.click(within(newForm).getByTestId("financial-modal-save-entry-btn"));

    await waitFor(() => {
      expect(within(modal).getByText("Taxa Instalação")).toBeInTheDocument();
    });

    // Registrar baixa em ent-1
    await user.click(within(modal).getByTestId("financial-entry-settle-btn-ent-1"));
    const settleForm = within(modal).getByTestId("financial-modal-settle-form");
    await user.click(within(settleForm).getByTestId("financial-modal-save-settle-btn"));

    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/financas/entries/ent-1/settlements`,
        expect.objectContaining({ principal_amount: 250 })
      );
    });

    // Mudar para aba Chaves PIX & Bancos e inserir no chat
    await user.click(within(modal).getByTestId("financial-modal-tab-accounts"));
    expect(await within(modal).findByText("12345678000199")).toBeInTheDocument();

    // Botão Inserir no chat preenche composer e fecha modal sem enviar POST /messages
    await user.click(within(modal).getByRole("button", { name: /Inserir no chat/i }));

    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    const composerInput = screen.getByPlaceholderText(/Digite sua mensagem/i) as HTMLTextAreaElement;
    expect(composerInput.value).toContain("12345678000199");
    expect(postSpy).not.toHaveBeenCalledWith(
      expect.stringContaining("/messages"),
      expect.anything()
    );

    // Garantir que também é possível usar fireEvent sem avisos
    fireEvent.change(composerInput, { target: { value: composerInput.value } });
  });
});
