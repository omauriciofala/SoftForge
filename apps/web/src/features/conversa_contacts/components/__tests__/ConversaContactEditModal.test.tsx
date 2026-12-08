import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  isValidCnpj,
  isValidCpf,
  isValidCpfCnpj,
} from "@/features/pessoas_todas/pessoasApi";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import {
  ConversaContactEditModal,
  type ConversaContactItem,
} from "../ConversaContactEditModal";

const BASE_CONTACT: ConversaContactItem = {
  id: "ct-link-1",
  workspace_id: "ws-link-1",
  name: "5531999990001",
  name_source: "perfil",
  phone: "5531999990001",
  wa_identity: "5531999990001@s.whatsapp.net",
  channel: "whatsapp",
  ficha: {},
  person_id: null,
};

const PERSONS_CATALOG = [
  {
    id: "pes-1",
    code: 101,
    name: "JOÃO DA SILVA CONSTRUÇÕES LTDA",
    profile_name: "João Obras",
    doc_num: "11222333000181",
    person_type: "PJ" as const,
  },
  {
    id: "pes-2",
    code: 102,
    name: "MARIA CLARA PEREIRA",
    profile_name: "Maria Clara",
    doc_num: "52998224725",
    person_type: "PF" as const,
  },
];

function mockPersonLookup(url: string, config?: { params?: Record<string, unknown> }) {
  if (!url.includes("/conversa/contacts/person-lookup")) return null;
  const q = String(config?.params?.q ?? "").trim().toLowerCase();
  const personType = config?.params?.person_type ? String(config.params.person_type) : null;
  if (q.length < 3) return { data: [] };
  const matches = PERSONS_CATALOG.filter((p) => {
    if (personType && p.person_type !== personType) return false;
    return (
      p.name.toLowerCase().includes(q) ||
      (p.profile_name || "").toLowerCase().includes(q) ||
      (p.doc_num || "").includes(q.replace(/\D+/g, "")) ||
      String(p.code).includes(q)
    );
  });
  return { data: matches };
}

describe("PZZ-NU9 — ConversaContactEditModal minimalista, gate 3 chars e cadastro rápido", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("valida CPF/CNPJ com dígitos verificadores e rejeita sequências repetidas", () => {
    expect(isValidCpf("529.982.247-25")).toBe(true);
    expect(isValidCpf("111.111.111-11")).toBe(false);
    expect(isValidCpf("123.456.789-00")).toBe(false);

    expect(isValidCnpj("11.222.333/0001-81")).toBe(true);
    expect(isValidCnpj("00.000.000/0000-00")).toBe(false);
    expect(isValidCnpj("11.222.333/0001-00")).toBe(false);

    expect(isValidCpfCnpj("52998224725")).toBe(true);
    expect(isValidCpfCnpj("11222333000181")).toBe(true);
    expect(isValidCpfCnpj("123456")).toBe(false);
  });

  it("exige 3+ caracteres com debounce para buscar Pessoa e vincula por CPF ou nome", async () => {
    const user = userEvent.setup();
    const getSpy = vi
      .spyOn(AXIOS_INSTANCE, "get")
      .mockImplementation(async (url: string, config?: unknown) => {
        const res = mockPersonLookup(url, config as { params?: Record<string, unknown> });
        if (res) return res as never;
        return { data: [] } as never;
      });
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({
      data: {
        ...BASE_CONTACT,
        name: "Maria Clara",
        person_id: "pes-2",
        person_name: "MARIA CLARA PEREIRA",
      },
    } as never);
    const onSaved = vi.fn();

    render(
      <ConversaContactEditModal
        open={true}
        workspaceId="ws-link-1"
        contact={BASE_CONTACT}
        onClose={vi.fn()}
        onSaved={onSaved}
      />
    );

    // 3 seções claras e nenhuma carga antecipada de /pessoas/list
    expect(screen.getByTestId("contact-data-section")).toBeInTheDocument();
    expect(screen.getByTestId("person-link-section")).toBeInTheDocument();
    expect(screen.getByTestId("organization-link-section")).toBeInTheDocument();
    expect(getSpy).not.toHaveBeenCalled();

    const searchInput = await screen.findByRole("textbox", {
      name: "Buscar Pessoa por nome, perfil, código ou CPF/CNPJ",
    });

    // 1. Menos de 3 caracteres -> exibe dica e não chama API nem exibe lista
    await user.type(searchInput, "Ma");
    expect(screen.getByTestId("person-search-min-chars-hint")).toBeInTheDocument();
    expect(screen.queryByTestId("person-search-results")).toBeNull();
    await new Promise((r) => setTimeout(r, 380));
    expect(getSpy).not.toHaveBeenCalled();

    // 2. 3+ caracteres ("Mar") -> busca sob demanda após debounce e exibe resultado
    await user.type(searchInput, "r");
    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-link-1/conversa/contacts/person-lookup",
        { params: { q: "Mar", limit: 8 } }
      );
    });
    expect(await screen.findByText(/MARIA CLARA PEREIRA/)).toBeInTheDocument();

    // 3. Digitar CPF com DV inválido -> alerta inline e não habilita criação
    await user.clear(searchInput);
    await user.type(searchInput, "12345678900");
    expect(await screen.findByRole("alert")).toHaveTextContent(/CPF ou CNPJ inválido/i);
    expect(screen.queryByRole("button", { name: /Cadastrar nova Pessoa com este/i })).toBeNull();

    // 4. Digitar CPF já existente (52998224725) -> match exato vincula e salva
    await user.clear(searchInput);
    await user.type(searchInput, "52998224725");
    const linkBtn = await screen.findByRole("button", { name: "Vincular Pessoa" });
    await user.click(linkBtn);

    const linkedCard = await screen.findByTestId("linked-person-card");
    expect(linkedCard).toHaveTextContent(/#102 — MARIA CLARA PEREIRA/);

    await user.click(screen.getByRole("button", { name: "Salvar" }));
    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-link-1/conversa/contacts/ct-link-1",
        {
          name: "Maria Clara",
          phone: "5531999990001",
          person_id: "pes-2",
        }
      );
    });
    expect(onSaved).toHaveBeenCalledTimes(1);
  });

  it("permite cadastro rápido inline direto pelo botão (+ Cadastrar nova pessoa) sem sair do modal e por CNPJ inédito", async () => {
    const user = userEvent.setup();
    const getSpy = vi
      .spyOn(AXIOS_INSTANCE, "get")
      .mockImplementation(async (url: string, config?: unknown) => {
        const lookup = mockPersonLookup(url, config as { params?: Record<string, unknown> });
        if (lookup) return lookup as never;
        if (url.includes("/brasilapi/cnpj/27865757000102")) {
          return {
            data: {
              razao_social: "GLOBO COMUNICACAO E PARTICIPACOES S/A",
              nome_fantasia: "TV Globo",
              email: "contato@tvglobo.com.br",
            },
          } as never;
        }
        return { data: [] } as never;
      });
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({
      data: {
        ...BASE_CONTACT,
        name: "Ana Teste",
        person_id: "pes-new-1",
        person_name: "Ana Teste Completa",
        person_code: 109,
        person_doc_num: "52998224725",
      },
    } as never);
    const onSaved = vi.fn();

    render(
      <ConversaContactEditModal
        open={true}
        workspaceId="ws-link-1"
        contact={{ ...BASE_CONTACT, name: "Ana Teste" }}
        onClose={vi.fn()}
        onSaved={onSaved}
      />
    );

    // 1. Abrir cadastro rápido diretamente pelo botão na seção 2 e cadastrar sem fechar o modal
    await user.click(screen.getByTestId("open-quick-person-btn"));
    const inlineForm = await screen.findByTestId("inline-quick-person-form");
    await user.clear(within(inlineForm).getByPlaceholderText(/Ex: Maria Aparecida/i));
    await user.type(
      within(inlineForm).getByPlaceholderText(/Ex: Maria Aparecida/i),
      "Ana Teste Completa"
    );
    await user.type(within(inlineForm).getByPlaceholderText(/CPF \(11\) ou CNPJ/i), "52998224725");
    await user.click(screen.getByTestId("quick-person-submit-btn"));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-link-1/conversa/contacts/ct-link-1",
        expect.objectContaining({
          create_person: {
            name: "ANA TESTE COMPLETA",
            person_type: "PF",
            doc_num: "52998224725",
            email: null,
          },
        })
      );
    });
    expect(await screen.findByTestId("quick-person-created-note")).toBeInTheDocument();
    expect(screen.getByTestId("linked-person-card")).toHaveTextContent(/#109 — Ana Teste Completa/);
    expect(onSaved).not.toHaveBeenCalled();

    // 2. Desvincular e testar CNPJ válido inédito com auto-consulta BrasilAPI
    await user.click(within(screen.getByTestId("linked-person-card")).getByRole("button", { name: "Desvincular" }));
    const searchInput = await screen.findByRole("textbox", {
      name: "Buscar Pessoa por nome, perfil, código ou CPF/CNPJ",
    });
    await user.type(searchInput, "27865757000102");
    const createBtn = await screen.findByRole("button", {
      name: /Cadastrar nova Pessoa com este CPF\/CNPJ/i,
    });
    await user.click(createBtn);

    const inlineForm2 = await screen.findByTestId("inline-quick-person-form");
    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith("/api/v1/brasilapi/cnpj/27865757000102");
    });
    expect(within(inlineForm2).getByDisplayValue("contato@tvglobo.com.br")).toBeInTheDocument();
  });

  it("exige 3+ caracteres em Organização N:1 mantendo empresa vinculada visível e exibe Auto-Cadastro ao desvincular Pessoa", async () => {
    const user = userEvent.setup();
    const linkedContact: ConversaContactItem = {
      ...BASE_CONTACT,
      name: "Maria Clara",
      person_id: "pes-2",
      person_name: "MARIA CLARA PEREIRA",
      person_code: 102,
      person_doc_num: "52998224725",
    };

    const getSpy = vi
      .spyOn(AXIOS_INSTANCE, "get")
      .mockImplementation(async (url: string, config?: unknown) => {
        const res = mockPersonLookup(url, config as { params?: Record<string, unknown> });
        if (res) return res as never;
        return { data: [] } as never;
      });
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({
      data: {
        ...linkedContact,
        person_id: null,
        person_name: null,
        organization_person_id: "pes-1",
        organization_person_name: "JOÃO DA SILVA CONSTRUÇÕES LTDA",
      },
    } as never);
    const postSpy = vi.spyOn(AXIOS_INSTANCE, "post").mockResolvedValue({
      data: {
        id: "inv-1",
        token: "Ab12Cd34Ef",
        default_role: "contact",
        roles: ["contact", "customer"],
        invite_mode: "basic_person",
        status: "pending",
        expires_at: "2026-11-30T00:00:00Z",
        registration_path: "/c/Ab12Cd34Ef",
        created_by_name: "Operador",
        created_at: "2026-11-28T22:00:00Z",
      },
    } as never);
    const onSendToChat = vi.fn().mockResolvedValue(undefined);

    render(
      <ConversaContactEditModal
        open={true}
        workspaceId="ws-link-1"
        contact={linkedContact}
        onClose={vi.fn()}
        onSaved={vi.fn()}
        onSendToChat={onSendToChat}
      />
    );

    const orgSection = await screen.findByTestId("organization-link-section");
    expect(within(orgSection).getByTestId("org-search-min-chars-hint")).toBeInTheDocument();
    expect(within(orgSection).queryByTestId("org-search-results")).toBeNull();

    const orgInput = within(orgSection).getByRole("textbox", {
      name: "Buscar Organização (PJ)",
    });
    await user.type(orgInput, "Jo");
    await new Promise((r) => setTimeout(r, 380));
    expect(getSpy).not.toHaveBeenCalled();

    await user.type(orgInput, "ã");
    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-link-1/conversa/contacts/person-lookup",
        { params: { q: "Joã", limit: 6, person_type: "PJ" } }
      );
    });
    expect(
      await within(orgSection).findByText(/JOÃO DA SILVA CONSTRUÇÕES LTDA/)
    ).toBeInTheDocument();
    expect(within(orgSection).queryByText(/MARIA CLARA PEREIRA/)).toBeNull();
    await user.click(within(orgSection).getByRole("button", { name: /Vincular/ }));

    // Limpar busca de empresa (< 3 chars) oculta a lista, mas mantém card da empresa vinculada visível
    await user.clear(orgInput);
    expect(within(orgSection).queryByTestId("org-search-results")).toBeNull();
    expect(await screen.findByTestId("linked-organization-card")).toHaveTextContent(
      /JOÃO DA SILVA CONSTRUÇÕES LTDA/
    );

    // Com Pessoa vinculada, seção inline de Auto-Cadastro fica oculta; ao Desvincular, aparece
    expect(screen.queryByTestId("inline-auto-cadastro-section")).toBeNull();
    const linkedCard = screen.getByTestId("linked-person-card");
    await user.click(within(linkedCard).getByRole("button", { name: "Desvincular" }));

    const autoSection = await screen.findByTestId("inline-auto-cadastro-section");
    await user.click(within(autoSection).getByRole("button", { name: "Gerar Link" }));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-link-1/conversa/contacts/ct-link-1",
        {
          person_id: null,
          organization_person_id: "pes-1",
        }
      );
      expect(postSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-link-1/pessoas/invites",
        expect.objectContaining({
          conversa_contact_id: "ct-link-1",
          invite_mode: "basic_person",
        })
      );
    });

    expect(await screen.findByTestId("inline-auto-cadastro-url")).toHaveTextContent(
      /\/c\/Ab12Cd34Ef$/
    );

    await user.click(within(autoSection).getByRole("button", { name: "Enviar no chat" }));
    await waitFor(() => {
      expect(onSendToChat).toHaveBeenCalledWith(expect.stringContaining("/c/Ab12Cd34Ef"));
    });
  });

  it("exibe CAIXA ALTA na digitação e envia create_person.name normalizado em CAIXA ALTA com acentos", async () => {
    const user = userEvent.setup();
    const unlinkedContact: ConversaContactItem = {
      ...BASE_CONTACT,
      id: "ct-quick-upper-1",
      name: "5531988887777",
      name_source: "phone",
      phone: "5531988887777",
      wa_identity: "5531988887777@s.whatsapp.net",
      channel: "whatsapp",
      person_id: null,
      person_name: null,
      person_code: null,
      person_doc_num: null,
      organization_person_id: null,
      organization_person_name: null,
    };

    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({ data: [] } as never);
    const patchSpy = vi.spyOn(AXIOS_INSTANCE, "patch").mockResolvedValue({
      data: {
        ...unlinkedContact,
        name: "5531988887777",
        person_id: "pes-quick-1",
        person_name: "ÁGUA & CAFÉ LTDA",
        person_code: 105,
        person_doc_num: "11222333000181",
      },
    } as never);

    render(
      <ConversaContactEditModal
        open={true}
        workspaceId="ws-link-1"
        contact={unlinkedContact}
        onClose={vi.fn()}
        onSaved={vi.fn()}
      />
    );

    await user.click(screen.getByTestId("open-quick-person-btn"));
    const inlineForm = await screen.findByTestId("inline-quick-person-form");
    const quickInput = within(inlineForm).getByPlaceholderText(
      "Ex: Maria Aparecida Souza ou Empresa S.A."
    );
    expect(quickInput).toHaveClass("uppercase");
    await user.clear(quickInput);
    await user.type(quickInput, "  água & café ltda ");
    await user.tab();
    expect(quickInput).toHaveValue("ÁGUA & CAFÉ LTDA");

    await user.type(
      within(inlineForm).getByPlaceholderText(/CPF \(11\) ou CNPJ/i),
      "11222333000181"
    );
    await user.click(screen.getByTestId("quick-person-submit-btn"));

    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-link-1/conversa/contacts/ct-quick-upper-1",
        expect.objectContaining({
          create_person: expect.objectContaining({
            name: "ÁGUA & CAFÉ LTDA",
            doc_num: "11222333000181",
          }),
        })
      );
    });
  });
});
