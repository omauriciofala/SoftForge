import React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider, useRouter } from "@/core/router";
import { MobileViewportContext } from "@/features/dashboard/MobileShell";
import { getFeatureBasePath, getRegisteredFeatures } from "@/features/registry";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { PessoasClientesView } from "../../../pessoas_clientes/PessoasClientesView";
import { PessoasColaboradoresView } from "../../../pessoas_colaboradores/PessoasColaboradoresView";
import { PessoasContatosView } from "../../../pessoas_contatos/PessoasContatosView";
import { PessoasFornecedoresView } from "../../../pessoas_fornecedores/PessoasFornecedoresView";
import { PessoasGruposView } from "../../../pessoas_grupos/PessoasGruposView";
import { buildPhoneCallUrl, type PessoasPerson } from "../../pessoasApi";
import { PessoasTodasView } from "../../PessoasTodasView";
import { getPessoasMobileParentPath, PESSOAS_SECTION_PATHS } from "../mobileNavigation";

const ws = { id: "ws-mobile-1", name: "Workspace Fictício", role: "member" };
vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({ activeWorkspace: ws, workspaces: [ws] }),
}));

function person(overrides: Partial<PessoasPerson>): PessoasPerson {
  return {
    person_type: "PF",
    status: "active",
    groups: [],
    group_ids: [],
    register_date: "2026-01-01",
    ...overrides,
  } as PessoasPerson;
}

const CAMPO = { id: "g-campo", name: "EQUIPE DE CAMPO", color: "#206bc4", description: null };
const ANA = person({
  id: "ana",
  name: "Ana Fictícia",
  is_employee: true,
  doc_num: "11111111111",
  ct_whatsapp_phone: "11900000001",
  mother_name: "Helena Exemplo",
  group_ids: [CAMPO.id],
  groups: [CAMPO],
});
const MERCADO = person({
  id: "mercado",
  name: "Mercado Modelo Ltda",
  profile_name: "Quitanda Fictícia",
  person_type: "PJ",
  is_customer: true,
  is_supplier: true,
  doc_num: "00000000000100",
  ct_mobile_phone: "11900000002",
  addr_street: "RUA EXEMPLO",
  addr_number: "100",
  addr_city: "SÃO PAULO",
  addr_state: "SP",
  group_ids: [CAMPO.id],
});
const PAULA = person({
  id: "paula",
  name: "Paula Portaria",
  is_contact: true,
  ct_landline_phone: "1130000003",
});
const DUPLA = person({
  id: "dupla",
  name: "Dora Duplo Tipo",
  is_employee: true,
  is_customer: true,
  is_contact: true,
  ct_mobile_phone: "11900000004",
});
const INATIVO = person({
  id: "inativo",
  name: "Ivo Inativo",
  is_employee: true,
  status: "inactive",
});

const VIEWS: Record<string, React.ComponentType> = {
  "/pes/todas": PessoasTodasView,
  "/pes/colab": PessoasColaboradoresView,
  "/pes/clientes": PessoasClientesView,
  "/pes/fornec": PessoasFornecedoresView,
  "/pes/contatos": PessoasContatosView,
  "/pes/grupos": PessoasGruposView,
};

const Routes: React.FC = () => {
  const { pathname } = useRouter();
  const View = VIEWS[pathname];
  return View ? <View /> : <div>Fora de Pessoas: {pathname}</div>;
};

const originalWidth = window.innerWidth;
const originalClipboard = Object.getOwnPropertyDescriptor(navigator, "clipboard");

function setup(path = "/pes/todas") {
  window.history.replaceState(null, "", path);
  const user = userEvent.setup();
  const writeText = vi.fn().mockResolvedValue(undefined);
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  let persons = [ANA, DUPLA, INATIVO, MERCADO, PAULA];
  vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
    if (url.includes("/pessoas/bootstrap"))
      return { data: { persons, groups: [CAMPO], kpis: {} } } as never;
    if (url.endsWith("/storage/persons/mercado/files")) {
      return {
        data: [
          {
            id: "f1",
            filename: "contrato-exemplo.pdf",
            file_size_bytes: 2048,
            download_url: "/api/f1",
          },
        ],
      } as never;
    }
    return { data: [] } as never;
  });
  const put = vi.spyOn(AXIOS_INSTANCE, "put").mockImplementation(async (url, body) => {
    const id = url.split("/").pop();
    const saved = { ...persons.find((p) => p.id === id)!, ...(body as object) };
    persons = persons.map((p) => (p.id === id ? saved : p));
    return { data: saved } as never;
  });
  const post = vi.spyOn(AXIOS_INSTANCE, "post").mockImplementation(async (_url, body) => {
    const saved = person({ ...(body as Partial<PessoasPerson>), id: "nova" });
    persons = [...persons, saved];
    return { data: saved } as never;
  });
  const setMobileFullscreen = vi.fn();
  const view = render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <RouterProvider>
        <MobileViewportContext.Provider value={{ isMobileFullscreen: false, setMobileFullscreen }}>
          <Routes />
        </MobileViewportContext.Provider>
      </RouterProvider>
    </QueryClientProvider>
  );
  return { user, writeText, put, post, setMobileFullscreen, ...view };
}

const title = () => screen.getByRole("heading", { level: 1 }).textContent;
const rows = (name: string) =>
  within(screen.getByRole("list", { name }))
    .getAllByRole("button")
    .map((b) => b.textContent);
const tile = (name: RegExp) => screen.findByRole("button", { name });
const back = (user: ReturnType<typeof userEvent.setup>) =>
  user.click(screen.getByRole("button", { name: "Voltar" }));

describe("NED-GY2 — Pessoas no celular", () => {
  beforeEach(() => {
    ws.role = "member";
    window.innerWidth = 390;
  });
  afterEach(() => {
    vi.restoreAllMocks();
    window.innerWidth = originalWidth;
    if (originalClipboard) Object.defineProperty(navigator, "clipboard", originalClipboard);
    else Reflect.deleteProperty(navigator, "clipboard");
  });

  it("usa os mesmos endereços do computador", () => {
    const features = getRegisteredFeatures();
    for (const [section, path] of Object.entries(PESSOAS_SECTION_PATHS)) {
      expect(getFeatureBasePath(features.find((f) => f.id === `pessoas_${section}`)!)).toBe(path);
    }
  });

  it("abre em quadros com a quantidade, contando quem tem mais de um tipo em cada um", async () => {
    const { setMobileFullscreen, unmount } = setup();
    await tile(/^Colaboradores/);
    expect(title()).toBe("Pessoas");
    expect(
      within(screen.getByRole("navigation", { name: "Pessoas" }))
        .getAllByRole("button")
        .map((b) => b.textContent)
    ).toEqual([
      "Colaboradores2",
      "Clientes2",
      "Fornecedores1",
      "Contatos2",
      "Todas as Pessoas5",
      "Grupos1",
    ]);
    expect(screen.queryByRole("button", { name: "Cadastrar" })).toBeNull();
    expect(setMobileFullscreen).toHaveBeenLastCalledWith(true);
    unmount();
    expect(setMobileFullscreen).toHaveBeenLastCalledWith(false);
  });

  it("a busca livre troca os quadros por resultados com o tipo, e limpar traz os quadros", async () => {
    const { user } = setup();
    await tile(/^Colaboradores/);
    const search = screen.getByRole("textbox", { name: "Buscar qualquer pessoa" });
    await user.type(search, "duplo");
    expect(rows("Resultados")).toEqual([
      expect.stringContaining("Cliente, Colaborador, Contato · (11) 90000-0004"),
    ]);
    expect(screen.queryByRole("navigation", { name: "Pessoas" })).toBeNull();
    await user.clear(search);
    await user.type(search, "quitanda");
    expect(rows("Resultados")[0]).toContain("MERCADO MODELO LTDA");
    await user.clear(search);
    await user.type(search, "ivo");
    expect(rows("Resultados")[0]).toContain("Inativo · Colaborador · Sem telefone");
    await user.clear(search);
    expect(screen.getByRole("navigation", { name: "Pessoas" })).toBeInTheDocument();
  });

  it("na busca, colaborador abre a folha e os demais abrem a ficha; voltar mantém a busca", async () => {
    const { user } = setup();
    await tile(/^Colaboradores/);
    const search = screen.getByRole("textbox", { name: "Buscar qualquer pessoa" });
    await user.type(search, "mercado");
    await user.click(screen.getByRole("button", { name: /MERCADO/ }));
    expect(title()).toBe("Cadastro");
    await back(user);
    await waitFor(() => expect(title()).toBe("Pessoas"));
    expect(screen.getByRole("textbox", { name: "Buscar qualquer pessoa" })).toHaveValue("mercado");
    await user.clear(search);
    await user.type(search, "ana");
    await user.click(screen.getByRole("button", { name: /ANA FICTÍCIA/ }));
    expect(screen.getByRole("dialog", { name: "ANA FICTÍCIA" })).toBeInTheDocument();
  });

  it.each([
    [/^Colaboradores/, "Colaboradores", "/pes/colab", ["ANA FICTÍCIA", "DORA DUPLO TIPO"]],
    [/^Clientes/, "Clientes", "/pes/clientes", ["DORA DUPLO TIPO", "MERCADO MODELO LTDA"]],
    [/^Fornecedores/, "Fornecedores", "/pes/fornec", ["MERCADO MODELO LTDA"]],
    [/^Contatos/, "Contatos", "/pes/contatos", ["DORA DUPLO TIPO", "PAULA PORTARIA"]],
  ])("o quadro %s abre a própria lista, com busca", async (button, label, path, names) => {
    const { user } = setup();
    await user.click(await tile(button));
    await waitFor(() => expect(title()).toBe(label));
    expect(window.location.pathname).toBe(path);
    await screen.findByRole("list", { name: label });
    expect(rows(label)).toEqual(names.map((n) => expect.stringContaining(n)));
    await user.type(screen.getByRole("textbox", { name: `Buscar em ${label}` }), "zzz");
    expect(screen.getByText("Nenhuma pessoa encontrada.")).toBeInTheDocument();
    await back(user);
    await waitFor(() => expect(title()).toBe("Pessoas"));
  });

  it("Todas as Pessoas mostra a lista inteira com os tipos", async () => {
    const { user } = setup();
    await user.click(await tile(/^Todas as Pessoas/));
    expect(rows("Todas as Pessoas")).toHaveLength(5);
    expect(rows("Todas as Pessoas")[3]).toContain("Cliente, Fornecedor");
    act(() => window.history.back());
    await waitFor(() => expect(title()).toBe("Pessoas"));
  });

  it("Grupos lista os grupos, e o grupo mostra as pessoas dele", async () => {
    const { user } = setup("/pes/grupos");
    await user.click(await tile(/EQUIPE DE CAMPO 2 pessoas/));
    expect(title()).toBe("EQUIPE DE CAMPO");
    expect(rows("EQUIPE DE CAMPO")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Cadastrar" })).toBeNull();
    await user.click(screen.getByRole("button", { name: /MERCADO/ }));
    expect(title()).toBe("Cadastro");
    await back(user);
    await waitFor(() => expect(title()).toBe("EQUIPE DE CAMPO"));
    await back(user);
    await waitFor(() => expect(title()).toBe("Grupos"));
  });

  it("a folha leva ao cadastro completo, e o Voltar do aparelho retorna à lista", async () => {
    const { user } = setup("/pes/colab");
    await user.click(await screen.findByRole("button", { name: /ANA FICTÍCIA/ }));
    await user.click(screen.getByRole("button", { name: "Ver cadastro completo" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    const card = screen.getByRole("article", { name: "ANA FICTÍCIA" });
    expect(within(card).getByRole("region", { name: "Dados" })).toHaveTextContent("111.111.111-11");
    await user.click(within(card).getByRole("button", { name: "Copiar" }));
    expect(screen.getByRole("dialog", { name: "ANA FICTÍCIA" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ver cadastro completo" })).toBeNull();
    act(() => window.history.back());
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(title()).toBe("Cadastro");
    act(() => window.history.back());
    await waitFor(() => expect(title()).toBe("Colaboradores"));
  });

  it("a ficha mostra as seções, os documentos e as ações, sem financeiro", async () => {
    setup("/pes/clientes?pessoa=mercado");
    const card = await screen.findByRole("article", { name: "MERCADO MODELO LTDA" });
    expect(card).toHaveTextContent("Cliente · Fornecedor");
    expect(within(card).getByRole("region", { name: "Dados" })).toHaveTextContent(
      "CNPJ00.000.000/0001-00"
    );
    expect(within(card).getByRole("region", { name: "Contato" })).toHaveTextContent(
      "E-mailNão informado"
    );
    expect(within(card).getByRole("region", { name: "Endereço" })).toHaveTextContent(
      "RUA EXEMPLO, 100"
    );
    const doc = await within(card).findByRole("link", { name: /contrato-exemplo\.pdf/ });
    expect(doc.getAttribute("href")).toContain("/api/f1");
    expect(within(card).getByRole("link", { name: "WhatsApp" })).toHaveAttribute(
      "href",
      "https://wa.me/5511900000002"
    );
    expect(within(card).getByRole("link", { name: "Ligar" })).toHaveAttribute(
      "href",
      "tel:+5511900000002"
    );
    expect(within(card).queryByRole("button", { name: "Copiar" })).toBeNull();
    expect(card).not.toHaveTextContent(/financeiro/i);
  });

  it("contato mantém o Copiar Dados do computador, e sem WhatsApp o botão fica desligado", async () => {
    const { user, writeText } = setup("/pes/contatos");
    await user.click(await screen.findByRole("button", { name: /PAULA PORTARIA/ }));
    await waitFor(() => expect(title()).toBe("Cadastro"));
    expect(screen.getByRole("button", { name: "WhatsApp" })).toBeDisabled();
    expect(screen.getByRole("link", { name: "Ligar" })).toHaveAttribute(
      "href",
      "tel:+551130000003"
    );
    await user.click(screen.getByRole("button", { name: "Copiar" }));
    expect(writeText).toHaveBeenCalledWith(
      "*DADOS DO CONTATO:*\nNOME: PAULA PORTARIA\nTEL.: (11) 3000-0003\nCPF:\nRG:\nMÃE:"
    );
    expect(await screen.findByText("Dados copiados.")).toBeInTheDocument();
  });

  it("colaborador que também é cliente abre a ficha na lista de Clientes, com Copiar", async () => {
    const { user } = setup("/pes/clientes");
    await user.click(await screen.findByRole("button", { name: /DORA DUPLO/ }));
    expect(title()).toBe("Cadastro");
    await user.click(screen.getByRole("button", { name: "Copiar" }));
    expect(screen.getByTestId("person-access-data-preview")).toHaveTextContent(
      "DADOS DO COLABORADOR"
    );
  });

  it("edita pelo celular, sem financeiro nem usuários, e volta para a ficha atualizada", async () => {
    const { user, put } = setup("/pes/colab?pessoa=ana");
    await user.click(await screen.findByRole("button", { name: "Editar" }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).queryByRole("button", { name: /Financeiro/ })).toBeNull();
    expect(within(dialog).queryByText(/Usuário do Sistema|Criar Usuário/)).toBeNull();
    const name = within(dialog).getByPlaceholderText(/Nome civil completo/);
    fireEvent.change(name, { target: { value: "Ana Atualizada" } });
    await user.click(within(dialog).getByRole("button", { name: "Endereço" }));
    await user.click(within(dialog).getByRole("button", { name: "Salvar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(put).toHaveBeenCalledWith(
      `/api/v1/workspaces/${ws.id}/pessoas/items/ana`,
      expect.objectContaining({ name: "ANA ATUALIZADA", is_employee: true })
    );
    expect(await screen.findByRole("article", { name: "ANA ATUALIZADA" })).toBeInTheDocument();
    expect(screen.getByText("Cadastro atualizado.")).toBeInTheDocument();
  });

  it("cadastra com o tipo da lista, abre a ficha nova e volta para a lista", async () => {
    const { user, post } = setup();
    await user.click(await tile(/^Fornecedores/));
    await user.click(await screen.findByRole("button", { name: "Cadastrar" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByPlaceholderText(/Nome civil completo/), {
      target: { value: "Cabos Fictícios" },
    });
    await user.click(within(dialog).getByRole("button", { name: "Salvar" }));
    expect(await screen.findByRole("article", { name: "CABOS FICTÍCIOS" })).toBeInTheDocument();
    expect(post.mock.calls[0][1]).toMatchObject({ is_supplier: true, is_customer: false });
    await back(user);
    await waitFor(() => expect(title()).toBe("Fornecedores"));
    expect(rows("Fornecedores")).toHaveLength(2);
  });

  it("cancelar e o Voltar do aparelho fecham o cadastro sem gravar", async () => {
    const { user, post } = setup("/pes/clientes");
    await user.click(await screen.findByRole("button", { name: "Cadastrar" }));
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await user.click(screen.getByRole("button", { name: "Cadastrar" }));
    act(() => window.history.back());
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(title()).toBe("Clientes");
    expect(post).not.toHaveBeenCalled();
  });

  it("quem só consulta não cadastra nem edita, nem pelo endereço direto", async () => {
    ws.role = "viewer";
    const { unmount } = setup("/pes/clientes?form=novo");
    await screen.findByRole("list", { name: "Clientes" });
    expect(screen.queryByRole("button", { name: "Cadastrar" })).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
    unmount();
    setup("/pes/clientes?pessoa=mercado&form=editar");
    await screen.findByRole("article");
    expect(screen.queryByRole("button", { name: "Editar" })).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("aberto por link direto, Voltar sobe uma tela por vez até a tela inicial", async () => {
    const { user } = setup("/pes/clientes?pessoa=mercado");
    await screen.findByRole("article");
    await back(user);
    expect(title()).toBe("Clientes");
    await back(user);
    expect(title()).toBe("Pessoas");
    await back(user);
    expect(screen.getByText("Fora de Pessoas: /home")).toBeInTheDocument();
    expect(getPessoasMobileParentPath("grupos", { grupo: "g", pessoa: "p" })).toBe(
      "/pes/grupos?grupo=g"
    );
  });

  it("avisa quando a pessoa do endereço não existe mais", async () => {
    setup("/pes/todas?pessoa=apagada");
    expect(await screen.findByText("Esta pessoa não está mais no cadastro.")).toBeInTheDocument();
  });

  it("no computador, a tela continua a mesma", async () => {
    window.innerWidth = 1280;
    setup("/pes/clientes");
    await waitFor(() => expect(screen.getByRole("table")).toHaveTextContent("MERCADO MODELO"));
    expect(screen.getByRole("button", { name: "Novo Cliente" })).toBeInTheDocument();
    expect(screen.queryByTestId("pessoas-mobile")).toBeNull();
  });

  it("monta o link de ligação só com número utilizável", () => {
    expect(buildPhoneCallUrl("(55) 90000-0005")).toBe("tel:+5555900000005");
    expect(buildPhoneCallUrl("5511900000001")).toBe("tel:+5511900000001");
    expect(buildPhoneCallUrl("123")).toBeNull();
  });
});
