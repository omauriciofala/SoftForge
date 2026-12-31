import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import type { PessoasPerson } from "../../pessoas_todas/pessoasApi";
import { PessoasColaboradoresView } from "../PessoasColaboradoresView";

const mockWs = { id: "ws-colab-1", name: "Workspace Fictício", role: "viewer" as const };

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({ activeWorkspace: mockWs, workspaces: [mockWs] }),
}));

function person(overrides: Partial<PessoasPerson>): PessoasPerson {
  return {
    name: "",
    doc_num: null,
    ct_whatsapp_phone: null,
    ct_mobile_phone: null,
    ct_landline_phone: null,
    pf_rg: null,
    mother_name: null,
    is_employee: true,
    status: "active",
    ...overrides,
  } as PessoasPerson;
}

const ANA = person({
  id: "p-ana",
  name: "Ana Fictícia Moreira",
  doc_num: "11111111111",
  ct_whatsapp_phone: "5511900000001",
  pf_rg: "11.111.111-1",
  mother_name: "Helena Moreira",
});
const JOAO = person({
  id: "p-joao",
  name: "João Exemplo",
  doc_num: "22222222222",
  ct_landline_phone: "1130000002",
});
const CARLOS = person({ id: "p-carlos", name: "Carlos Teste", ct_mobile_phone: "11900000003" });

const originalWidth = window.innerWidth;
const originalClipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");

const bootstrap = (persons: PessoasPerson[]) => ({ data: { persons, groups: [] } }) as never;

function setup(people: PessoasPerson[] = [ANA, JOAO, CARLOS]) {
  const user = userEvent.setup();
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  const get = vi.spyOn(AXIOS_INSTANCE, "get").mockResolvedValue(bootstrap(people));
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider>
        <PessoasColaboradoresView />
      </RouterProvider>
    </QueryClientProvider>
  );
  return { user, writeText, get };
}

const names = () =>
  within(screen.getByRole("list", { name: "Colaboradores" }))
    .getAllByRole("button")
    .map((b) => b.textContent);

describe("NED-GY2 — Colaboradores no celular", () => {
  beforeEach(() => {
    window.innerWidth = 390;
    window.history.replaceState(null, "", "/pes/colab");
  });
  afterEach(() => {
    vi.restoreAllMocks();
    window.innerWidth = originalWidth;
    if (originalClipboard) Object.defineProperty(navigator, "clipboard", originalClipboard);
    else Reflect.deleteProperty(navigator, "clipboard");
  });

  it("lista só colaboradores ativos, sem cortar em páginas nem mostrar a tela do computador", async () => {
    const many = Array.from({ length: 45 }, (_, i) =>
      person({ id: `p-${i}`, name: `Pessoa Fictícia ${i}` })
    );
    many.push(
      person({ id: "p-inativo", name: "Inativo Teste", status: "inactive" }),
      person({ id: "p-cliente", name: "Cliente Teste", is_employee: false })
    );
    const { get } = setup(many);
    await screen.findByRole("button", { name: /PESSOA FICTÍCIA 44/ });
    expect(names()).toHaveLength(45);
    expect(get).toHaveBeenCalledWith(`/api/v1/workspaces/${mockWs.id}/pessoas/bootstrap`);
    expect(screen.queryByRole("table")).toBeNull();
    expect(screen.queryByText("Novo Colaborador")).toBeNull();
  });

  it.each([
    ["nome sem acento", "joao", "JOÃO EXEMPLO"],
    ["telefone com pontuação", "(11) 90000-0001", "ANA FICTÍCIA MOREIRA"],
    ["telefone fixo", "3000-0002", "JOÃO EXEMPLO"],
    ["CPF com pontuação", "222.222.222-22", "JOÃO EXEMPLO"],
    ["CPF só com números", "11111111111", "ANA FICTÍCIA MOREIRA"],
  ])("busca por %s", async (_label, query, expected) => {
    const { user } = setup();
    await screen.findByRole("button", { name: /ANA FICTÍCIA/ });
    await user.type(screen.getByRole("textbox", { name: "Buscar em Colaboradores" }), query);
    expect(names()).toHaveLength(1);
    expect(names()[0]).toContain(expected);
  });

  it("avisa quando a busca não encontra ninguém e volta à lista ao limpar", async () => {
    const { user } = setup();
    await screen.findByRole("button", { name: /ANA FICTÍCIA/ });
    await user.type(screen.getByRole("textbox", { name: "Buscar em Colaboradores" }), "zzz");
    expect(screen.getByText("Nenhuma pessoa encontrada.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Limpar campo" }));
    expect(names()).toHaveLength(3);
  });

  it("copia o Curto com dois toques depois da busca", async () => {
    const { user, writeText } = setup();
    await user.click(await screen.findByRole("button", { name: /ANA FICTÍCIA/ }));
    const dialog = screen.getByRole("dialog", { name: "ANA FICTÍCIA MOREIRA" });
    expect(within(dialog).getByRole("radio", { name: "Curto" })).toBeChecked();
    expect(within(dialog).queryByRole("status")).toBeNull();

    await user.click(within(dialog).getByRole("button", { name: "Copiar" }));
    const expected = [
      "*DADOS DO COLABORADOR:*",
      "NOME: ANA FICTÍCIA MOREIRA",
      "TEL.: (11) 90000-0001",
      "CPF: 111.111.111-11",
    ].join("\n");
    expect(writeText).toHaveBeenCalledWith(expected);
    expect(screen.getByTestId("person-access-data-preview").textContent).toBe(expected);
    expect(await within(dialog).findByRole("button", { name: "Copiado" })).toBeInTheDocument();
  });

  it("Completo inclui RG e nome da mãe, e o WhatsApp leva o texto da prévia sem número", async () => {
    const { user } = setup();
    await user.click(await screen.findByRole("button", { name: /ANA FICTÍCIA/ }));
    await user.click(screen.getByRole("radio", { name: "Completo" }));

    const preview = screen.getByTestId("person-access-data-preview").textContent!;
    expect(preview).toContain("RG: 11.111.111-1\nMÃE: HELENA MOREIRA");

    const link = screen.getByRole("link", { name: "WhatsApp" });
    const url = new URL(link.getAttribute("href")!);
    expect(url.origin + url.pathname).toBe("https://wa.me/");
    expect(url.searchParams.get("text")).toBe(preview);
    expect(link).toHaveAttribute("target", "_blank");
  });

  it("avisa o que falta antes do envio, conforme a opção marcada", async () => {
    const { user } = setup();
    await user.click(await screen.findByRole("button", { name: /CARLOS TESTE/ }));
    expect(screen.getByRole("status")).toHaveTextContent(
      "Falta no cadastro: CPF. O campo vai em branco."
    );
    await user.click(screen.getByRole("radio", { name: "Completo" }));
    expect(screen.getByRole("status")).toHaveTextContent(
      "Falta no cadastro: CPF, RG e nome da mãe. Os campos vão em branco."
    );
  });

  it("volta para o Curto a cada abertura e fecha pelo botão, pelo fundo e com Esc", async () => {
    const { user } = setup();
    const open = async () => {
      await user.click(await screen.findByRole("button", { name: /ANA FICTÍCIA/ }));
      expect(screen.getByRole("radio", { name: "Curto" })).toBeChecked();
    };
    await open();
    await user.click(screen.getByRole("radio", { name: "Completo" }));
    await user.click(screen.getByRole("button", { name: "Fechar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await open();
    fireEvent.click(screen.getByTestId("person-access-data-backdrop"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await open();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("avisa quando o aparelho não deixa copiar", async () => {
    const { user, writeText } = setup();
    writeText.mockRejectedValue(new Error("bloqueado"));
    await user.click(await screen.findByRole("button", { name: /ANA FICTÍCIA/ }));
    await user.click(screen.getByRole("button", { name: "Copiar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Não foi possível copiar");
  });

  it("mostra a falha ao carregar e permite tentar de novo", async () => {
    const { user, get } = setup();
    await screen.findByRole("button", { name: /ANA FICTÍCIA/ });
    get.mockRejectedValue(new Error("fora do ar"));
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <RouterProvider>
          <PessoasColaboradoresView />
        </RouterProvider>
      </QueryClientProvider>
    );
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Não foi possível carregar as pessoas.");
    get.mockResolvedValue(bootstrap([CARLOS]));
    await user.click(within(alert).getByRole("button", { name: "Tentar" }));
    expect(await screen.findAllByRole("button", { name: /CARLOS TESTE/ })).toHaveLength(2);
  });
});
