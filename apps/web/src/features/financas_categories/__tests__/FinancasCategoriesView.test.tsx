import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { FinancasCategoriesView } from "../FinancasCategoriesView";
import { suggestNextCategoryCode, type FinancasCategoryItem } from "../CategoryFormModal";

const mockGet = vi.fn();
const mockPost = vi.fn();
const mockPatch = vi.fn();
const mockDelete = vi.fn();

vi.mock("@/lib/api-client", () => ({
  AXIOS_INSTANCE: {
    get: (...args: any[]) => mockGet(...args),
    post: (...args: any[]) => mockPost(...args),
    patch: (...args: any[]) => mockPatch(...args),
    delete: (...args: any[]) => mockDelete(...args),
  },
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => {
  const ctx = {
    activeWorkspace: {
      id: "ws-fin-1",
      name: "Workspace Teste",
      slug: "ws-teste",
      role: "owner",
    },
  };
  return {
    useWorkspaces: () => ctx,
    useOptionalWorkspaces: () => ctx,
  };
});

const INITIAL_CATEGORIES: FinancasCategoryItem[] = [
  {
    id: "inc-1",
    workspace_id: "ws-fin-1",
    code: "1.1",
    name: "RECEITAS OPERACIONAIS",
    category_type: "income",
    parent_id: null,
    parent_name: null,
    status: true,
    description: null,
    entries_count: 0,
    subcategories_count: 1,
    total_amount: 0,
    level: 1,
    is_leaf: false,
    can_receive_entries: false,
    full_path: "RECEITAS OPERACIONAIS",
    consolidated_entries_count: 2,
    consolidated_total_amount: 3500,
  },
  {
    id: "inc-2",
    workspace_id: "ws-fin-1",
    code: "1.1.01",
    name: "SERVIÇOS E RECORRÊNCIA",
    category_type: "income",
    parent_id: "inc-1",
    parent_name: "RECEITAS OPERACIONAIS",
    status: true,
    description: null,
    entries_count: 0,
    subcategories_count: 1,
    total_amount: 0,
    level: 2,
    is_leaf: false,
    can_receive_entries: false,
    full_path: "RECEITAS OPERACIONAIS › SERVIÇOS E RECORRÊNCIA",
    consolidated_entries_count: 2,
    consolidated_total_amount: 3500,
  },
  {
    id: "inc-3",
    workspace_id: "ws-fin-1",
    code: "1.1.01.01",
    name: "Mensalidades e Contratos",
    category_type: "income",
    parent_id: "inc-2",
    parent_name: "SERVIÇOS E RECORRÊNCIA",
    status: true,
    description: null,
    entries_count: 2,
    subcategories_count: 0,
    total_amount: 3500,
    level: 3,
    is_leaf: true,
    can_receive_entries: true,
    full_path: "RECEITAS OPERACIONAIS › SERVIÇOS E RECORRÊNCIA › Mensalidades e Contratos",
    consolidated_entries_count: 2,
    consolidated_total_amount: 3500,
  },
  {
    id: "exp-1",
    workspace_id: "ws-fin-1",
    code: "2.2",
    name: "DESPESAS COM PESSOAL E SÓCIOS",
    category_type: "expense",
    parent_id: null,
    parent_name: null,
    status: true,
    description: null,
    entries_count: 0,
    subcategories_count: 1,
    total_amount: 0,
    level: 1,
    is_leaf: false,
    can_receive_entries: false,
    full_path: "DESPESAS COM PESSOAL E SÓCIOS",
    consolidated_entries_count: 1,
    consolidated_total_amount: 1200,
  },
  {
    id: "exp-2",
    workspace_id: "ws-fin-1",
    code: "2.2.01",
    name: "SALÁRIOS E PRÓ-LABORE",
    category_type: "expense",
    parent_id: "exp-1",
    parent_name: "DESPESAS COM PESSOAL E SÓCIOS",
    status: true,
    description: null,
    entries_count: 0,
    subcategories_count: 2,
    total_amount: 0,
    level: 2,
    is_leaf: false,
    can_receive_entries: false,
    full_path: "DESPESAS COM PESSOAL E SÓCIOS › SALÁRIOS E PRÓ-LABORE",
    consolidated_entries_count: 1,
    consolidated_total_amount: 1200,
  },
  {
    id: "exp-3",
    workspace_id: "ws-fin-1",
    code: "2.2.01.01",
    name: "Salários Mensais",
    category_type: "expense",
    parent_id: "exp-2",
    parent_name: "SALÁRIOS E PRÓ-LABORE",
    status: true,
    description: null,
    entries_count: 1,
    subcategories_count: 0,
    total_amount: 1200,
    level: 3,
    is_leaf: true,
    can_receive_entries: true,
    full_path: "DESPESAS COM PESSOAL E SÓCIOS › SALÁRIOS E PRÓ-LABORE › Salários Mensais",
    consolidated_entries_count: 1,
    consolidated_total_amount: 1200,
  },
  {
    id: "exp-4",
    workspace_id: "ws-fin-1",
    code: "2.2.01.02",
    name: "13º Salário",
    category_type: "expense",
    parent_id: "exp-2",
    parent_name: "SALÁRIOS E PRÓ-LABORE",
    status: true,
    description: null,
    entries_count: 0,
    subcategories_count: 0,
    total_amount: 0,
    level: 3,
    is_leaf: true,
    can_receive_entries: true,
    full_path: "DESPESAS COM PESSOAL E SÓCIOS › SALÁRIOS E PRÓ-LABORE › 13º Salário",
    consolidated_entries_count: 0,
    consolidated_total_amount: 0,
  },
];

describe("D3A-8CW — Árvore hierárquica de Categorias Financeiras (/fin/categ)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockGet.mockResolvedValue({ data: INITIAL_CATEGORIES });
    mockPost.mockImplementation(async (_url, body) => ({
      data: {
        ...INITIAL_CATEGORIES[6],
        id: `new-${Math.random().toString(36).slice(2, 7)}`,
        code: body.code,
        name: body.name,
        parent_id: body.parent_id,
        category_type: body.category_type,
        level: 3,
        is_leaf: true,
        can_receive_entries: true,
      },
    }));
  });

  afterEach(() => {
    cleanup();
  });

  it("calcula o próximo código sequencial corretamente por nível e pai", () => {
    expect(suggestNextCategoryCode(INITIAL_CATEGORIES, "expense", "exp-2")).toBe("2.2.01.03");
    expect(suggestNextCategoryCode(INITIAL_CATEGORIES, "expense", "exp-1")).toBe("2.2.02");
    expect(suggestNextCategoryCode(INITIAL_CATEGORIES, "expense", null)).toBe("2.3");
    expect(suggestNextCategoryCode(INITIAL_CATEGORIES, "income", null)).toBe("1.2");
  });

  it("exibe abas Receita/Despesa, árvore de 3 níveis recolhível, consolidação e ações corretas por nível", async () => {
    render(<FinancasCategoriesView />);

    await screen.findByText("DESPESAS COM PESSOAL E SÓCIOS");
    expect(screen.getByText("SALÁRIOS E PRÓ-LABORE")).toBeInTheDocument();
    expect(screen.getByText("Salários Mensais")).toBeInTheDocument();
    expect(screen.getByText("13º Salário")).toBeInTheDocument();

    // Aba de Despesa exibe contagem e valores consolidados no Grupo pai
    expect(screen.getByRole("tab", { name: /Categorias de despesa \(4\)/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Categorias de receita \(3\)/i })).toBeInTheDocument();

    // Nível 1 e 2 têm '+', Nível 3 não tem '+'; folha usada (Salários Mensais) tem Excluir desabilitado; pai com filhos não mostra Excluir
    expect(screen.getByLabelText("Adicionar subcategoria em DESPESAS COM PESSOAL E SÓCIOS")).toBeInTheDocument();
    expect(screen.getByLabelText("Adicionar subcategoria em SALÁRIOS E PRÓ-LABORE")).toBeInTheDocument();
    expect(screen.queryByLabelText("Adicionar subcategoria em Salários Mensais")).not.toBeInTheDocument();

    expect(screen.queryByLabelText("Excluir SALÁRIOS E PRÓ-LABORE")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Excluir Salários Mensais")).toBeDisabled();
    expect(screen.getByLabelText("Excluir 13º Salário")).not.toBeDisabled();

    // Recolher Grupo 2.2 oculta filhos e subfilhos
    fireEvent.click(screen.getByLabelText("Recolher DESPESAS COM PESSOAL E SÓCIOS"));
    expect(screen.queryByText("SALÁRIOS E PRÓ-LABORE")).not.toBeInTheDocument();
    expect(screen.queryByText("Salários Mensais")).not.toBeInTheDocument();

    // Expandir restaura
    fireEvent.click(screen.getByLabelText("Expandir DESPESAS COM PESSOAL E SÓCIOS"));
    expect(screen.getByText("Salários Mensais")).toBeInTheDocument();

    // Trocar para aba de Receitas
    fireEvent.click(screen.getByRole("tab", { name: /Categorias de receita/i }));
    expect(screen.getByText("RECEITAS OPERACIONAIS")).toBeInTheDocument();
    expect(screen.getByText("Mensalidades e Contratos")).toBeInTheDocument();
  });

  it("abre modal ao clicar em '+' sugerindo próximo código e suporta 'Criar e adicionar outra'", async () => {
    render(<FinancasCategoriesView />);

    await screen.findByText("SALÁRIOS E PRÓ-LABORE");
    fireEvent.click(screen.getByLabelText("Adicionar subcategoria em SALÁRIOS E PRÓ-LABORE"));

    const codeInput = await screen.findByPlaceholderText("Ex.: 2.2.01.01");
    expect((codeInput as HTMLInputElement).value).toBe("2.2.01.03");

    const nameInput = screen.getByLabelText("Nome da categoria") as HTMLInputElement;
    fireEvent.change(nameInput, { target: { value: "Férias e Adicionais" } });

    fireEvent.click(screen.getByRole("button", { name: "Criar e adicionar outra" }));

    await waitFor(() => {
      expect(mockPost).toHaveBeenCalledWith(
        "/api/v1/workspaces/ws-fin-1/financas/categories",
        expect.objectContaining({
          code: "2.2.01.03",
          name: "Férias e Adicionais",
          category_type: "expense",
          parent_id: "exp-2",
          status: true,
        })
      );
    });

    // Modal continua aberto, nome limpo e próximo código recalculado para 2.2.01.04
    await waitFor(() => {
      expect((screen.getByLabelText("Nome da categoria") as HTMLInputElement).value).toBe("");
      expect((screen.getByPlaceholderText("Ex.: 2.2.01.01") as HTMLInputElement).value).toBe(
        "2.2.01.04"
      );
    });
  });
});
