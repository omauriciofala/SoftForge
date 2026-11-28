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

describe("TNG-FK7 — ConversaContactEditModal & validadores CPF/CNPJ", () => {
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

  it("usa campo único inteligente: vincula Pessoa existente por nome/CPF, destaca duplicado e bloqueia DV inválido", async () => {
    const user = userEvent.setup();
    vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue({
      data: PERSONS_CATALOG,
    } as never);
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

    const searchInput = await screen.findByRole("textbox", {
      name: "Buscar Pessoa por nome, perfil, código ou CPF/CNPJ",
    });
    expect(screen.queryByRole("tablist")).toBeNull();

    // 1. Digitar CPF com DV inválido -> alerta inline e não habilita criação
    await user.type(searchInput, "12345678900");
    expect(await screen.findByRole("alert")).toHaveTextContent(/CPF ou CNPJ inválido/i);
    expect(screen.queryByRole("button", { name: /Cadastrar nova Pessoa/i })).toBeNull();

    // 2. Digitar CPF já existente (52998224725) -> destaca correspondência exata sem permitir criação duplicada
    await user.clear(searchInput);
    await user.type(searchInput, "52998224725");
    expect(screen.queryByRole("button", { name: /Cadastrar nova Pessoa/i })).toBeNull();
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

  it("permite cadastro rápido inline ao digitar CNPJ válido inédito com auto-consulta BrasilAPI", async () => {
    const user = userEvent.setup();
    const getSpy = vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/pessoas/list")) {
        return { data: PERSONS_CATALOG } as never;
      }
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
        name: "TV Globo",
        person_id: "pes-new-1",
      },
    } as never);

    render(
      <ConversaContactEditModal
        open={true}
        workspaceId="ws-link-1"
        contact={BASE_CONTACT}
        onClose={vi.fn()}
        onSaved={vi.fn()}
      />
    );

    const searchInput = await screen.findByRole("textbox", {
      name: "Buscar Pessoa por nome, perfil, código ou CPF/CNPJ",
    });

    // CNPJ válido inédito: 27865757000102
    await user.type(searchInput, "27865757000102");
    const createBtn = await screen.findByRole("button", {
      name: /Cadastrar nova Pessoa com este CPF\/CNPJ/i,
    });
    await user.click(createBtn);

    const inlineForm = await screen.findByTestId("inline-quick-person-form");
    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith("/api/v1/brasilapi/cnpj/27865757000102");
    });

    expect(
      within(inlineForm).getByDisplayValue("GLOBO COMUNICACAO E PARTICIPACOES S/A")
    ).toBeInTheDocument();
    expect(within(inlineForm).getByDisplayValue("contato@tvglobo.com.br")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Salvar" }));
    await waitFor(() => {
      expect(patchSpy).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-link-1/conversa/contacts/ct-link-1",
        {
          name: "TV Globo",
          phone: "5531999990001",
          create_person: {
            name: "GLOBO COMUNICACAO E PARTICIPACOES S/A",
            person_type: "PJ",
            doc_num: "27865757000102",
            email: "contato@tvglobo.com.br",
          },
        }
      );
    });
  });
});
