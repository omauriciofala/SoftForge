import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ConversaInboxView } from "@/features/conversa_inbox/ConversaInboxView";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-ficha-lb-1",
  name: "Workspace Ficha & Lightbox",
  slug: "ws-ficha-lb",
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

describe("Tarefas #147 & #148 — Modal Editar Contato na Ficha + Sidebar de Legenda/Metadados no Lightbox", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    mockNavigate.mockReset();
  });

  it("abre o modal compartilhado Editar Contato & Vínculo com Pessoa direto da Ficha em /crm/inbox e atualiza Ficha + Header após salvar", async () => {
    const user = userEvent.setup();

    let contactState = {
      id: "ct-edit-1",
      name: "5599912345678",
      name_source: "perfil",
      phone: "5599912345678",
      wa_identity: "5599912345678@s.whatsapp.net",
      channel: "whatsapp",
      person_id: null as string | null,
      person_name: null as string | null,
      ficha: {},
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-edit-1",
              code: "CNV-ED01",
              workspace_id: mockWs.id,
              contact_id: contactState.id,
              contact_name: contactState.name,
              contact_wa_identity: contactState.wa_identity,
              contact_phone: contactState.phone,
              contact_person_id: contactState.person_id,
              contact_person_name: contactState.person_name,
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: "2026-11-18T10:00:00Z",
              closed_at: null,
            },
          ],
        };
      }
      if (url.includes("/conversa/threads/th-edit-1/messages")) {
        return { data: [] };
      }
      if (url.includes("/conversa/contacts/ct-edit-1")) {
        return { data: contactState };
      }
      if (url.includes("/conversa/contacts/person-lookup") || url.includes("/pessoas/list")) {
        return {
          data: [
            {
              id: "person-99",
              code: 99,
              name: "CONSTRUTORA PARAU LTDA",
              profile_name: "Carlos Campo",
              doc_num: "11222333000181",
              person_type: "PJ",
            },
          ],
        };
      }
      return { data: [] };
    });

    const patchSpy = vi
      .spyOn(AXIOS_INSTANCE, "patch")
      .mockImplementation(async (url: string, body: any) => {
        if (url.includes("/conversa/contacts/ct-edit-1")) {
          contactState = {
            ...contactState,
            name: body.name,
            name_source: "manual",
            phone: body.phone ?? contactState.phone,
            person_id: body.person_id,
            person_name:
              body.person_id === "person-99" ? "CONSTRUTORA PARAU LTDA" : null,
          };
          return { data: contactState };
        }
        return { data: {} };
      });

    render(<ConversaInboxView />);

    await user.click(
      await screen.findByRole("button", { name: /Abrir Ficha de 5599912345678/i })
    );

    expect(screen.queryByTestId("inbox-header-gallery-btn")).toBeNull();

    const toolbar = screen.getByRole("toolbar", { name: "Ações rápidas do contato" });
    const editContactBtn = within(toolbar).getByTestId("inbox-ficha-edit-contact-btn");
    const historyBtn = within(toolbar).getByTestId("inbox-ficha-history-btn");
    const fichaGalleryBtn = within(toolbar).getByTestId("inbox-ficha-gallery-btn");
    expect(screen.queryByRole("button", { name: "Histórico de Conversas do Contato" })).toBe(
      historyBtn
    );

    await user.click(editContactBtn);

    const modal = await screen.findByRole("dialog");
    expect(
      within(modal).getByText("Editar Contato & Vínculo com Pessoa")
    ).toBeTruthy();

    // Digita 3+ caracteres no campo de busca e seleciona a Pessoa existente (#99 — CONSTRUTORA PARAU LTDA); como o nome era numérico, adota "Carlos Campo"
    const personSearchInput = within(modal).getByRole("textbox", {
      name: "Buscar Pessoa por nome, perfil, código ou CPF/CNPJ",
    });
    await user.type(personSearchInput, "CON");
    const matchingPersons = await within(modal).findAllByText(
      /#99 — CONSTRUTORA PARAU LTDA/i
    );
    await user.click(matchingPersons[0]);

    const saveBtn = within(modal).getByRole("button", { name: /^Salvar$/i });
    await user.click(saveBtn);

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/contacts/ct-edit-1`,
        expect.objectContaining({
          name: "Carlos Campo",
          person_id: "person-99",
        })
      );
    });

    const headerPerson = await screen.findByTestId("inbox-header-person-name");
    expect(headerPerson.textContent).toBe("CONSTRUTORA PARAU LTDA");
    const fichaPerson = await screen.findByTestId("inbox-ficha-person-name");
    expect(fichaPerson.textContent).toBe("CONSTRUTORA PARAU LTDA");

    await user.click(historyBtn);
    expect(mockNavigate).toHaveBeenCalledWith("/crm/contatos/ct-edit-1/historico");

    await user.click(fichaGalleryBtn);
    expect(
      await screen.findByRole("heading", { name: "Galeria da conversa" })
    ).toBeTruthy();
  });

  it("abre o Lightbox com painel lateral oculto por padrão, abre Detalhes sob demanda, herda a legenda e salva edição + atributos via PATCH", async () => {
    const user = userEvent.setup();

    let messageState = {
      id: "msg-img-1",
      thread_id: "th-img-1",
      direction: "inbound" as const,
      sender_type: "contact",
      sender_name: "Ederson Obra",
      message_type: "image",
      body: "POP01-FH01-CAIXA-01",
      media_url: "/api/v1/storage/files/11111111-1111-1111-1111-111111111111/download",
      media_mime_type: "image/jpeg",
      stored_file_id: "11111111-1111-1111-1111-111111111111",
      stored_file_code: "ARQ-1111",
      media_deleted: false,
      metadata_json: { lote: "L01" } as Record<string, unknown>,
      status: "delivered",
      created_at: "2026-11-18T11:30:00Z",
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/conversa/threads") && !url.includes("/messages")) {
        return {
          data: [
            {
              id: "th-img-1",
              code: "CNV-IMG1",
              workspace_id: mockWs.id,
              contact_id: "ct-img-1",
              contact_name: "Ederson Obra",
              contact_wa_identity: "5599988881111@s.whatsapp.net",
              contact_phone: "5599988881111",
              channel: "whatsapp",
              status: "open",
              unread_count: 0,
              is_test: false,
              ai_paused: false,
              window_open: true,
              started_at: "2026-11-18T11:00:00Z",
              closed_at: null,
            },
          ],
        };
      }
      if (url.includes("/conversa/threads/th-img-1/messages")) {
        return { data: [messageState] };
      }
      if (url.includes("/conversa/contacts/ct-img-1")) {
        return {
          data: {
            id: "ct-img-1",
            name: "Ederson Obra",
            name_source: "manual",
            phone: "5599988881111",
            wa_identity: "5599988881111@s.whatsapp.net",
            channel: "whatsapp",
            ficha: {},
          },
        };
      }
      return { data: [] };
    });

    const patchSpy = vi
      .spyOn(AXIOS_INSTANCE, "patch")
      .mockImplementation(async (url: string, body: any) => {
        if (url.includes("/conversa/threads/th-img-1/messages/msg-img-1")) {
          messageState = {
            ...messageState,
            body: body.caption,
            metadata_json: body.metadata_json,
          };
          return { data: messageState };
        }
        return { data: {} };
      });

    render(<ConversaInboxView />);

    const thumbBtn = await screen.findByTitle("Ampliar imagem na Galeria (Lightbox)");
    await user.click(thumbBtn);

    // Por padrão o Lightbox abre limpo, com o painel lateral de detalhes oculto
    expect(screen.queryByTestId("lightbox-details-sidebar")).toBeNull();

    // Abrir painel de detalhes sob demanda pelo botão do cabeçalho
    const toggleDetailsBtn = await screen.findByRole("button", {
      name: "Alternar painel lateral de detalhes",
    });
    await user.click(toggleDetailsBtn);

    const sidebar = await screen.findByTestId("lightbox-details-sidebar");
    expect(within(sidebar).getByText("ARQ-1111")).toBeTruthy();

    const captionInput = within(sidebar).getByTestId(
      "lightbox-caption-input"
    ) as HTMLTextAreaElement;
    expect(captionInput.value).toBe("POP01-FH01-CAIXA-01");

    await user.clear(captionInput);
    await user.type(captionInput, "POP01-FH01-P50-R02-C09");

    const attrKeyInput = within(sidebar).getByLabelText("Nome do novo atributo");
    const attrValInput = within(sidebar).getByLabelText("Valor do novo atributo");
    await user.type(attrKeyInput, "fusoes");
    await user.type(attrValInput, "12");
    await user.click(within(sidebar).getByRole("button", { name: "Adicionar atributo" }));

    const saveBtn = within(sidebar).getByRole("button", { name: /^Salvar$/i });
    await user.click(saveBtn);

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        `/api/v1/workspaces/${mockWs.id}/conversa/threads/th-img-1/messages/msg-img-1`,
        {
          caption: "POP01-FH01-P50-R02-C09",
          metadata_json: { lote: "L01", fusoes: "12" },
        }
      );
    });
  });
});
