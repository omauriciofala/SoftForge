import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { PessoasPublicAutoCadastroPage } from "../PessoasPublicAutoCadastroPage";

describe("4JZ-R3K — PessoasPublicAutoCadastroPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("renderiza formulário enxuto com prefill do contato, validação CPF/CNPJ e e-mail, expande Dados adicionais e trata 409/sucesso", async () => {
    const user = userEvent.setup();
    let postCall = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/api/v1/pessoas/auto-cadastro/tok-pub-1") && (!init?.method || init.method === "GET")) {
        return new Response(
          JSON.stringify({
            token: "tok-pub-1",
            workspace_name: "Construtora Beta",
            default_role: "customer",
            roles: ["customer", "contact"],
            invite_mode: "basic_person",
            expires_at: "2026-12-01T00:00:00Z",
            prefill_name: "Ana Paula",
            prefill_phone: "31988887777",
            education_levels: ["Ensino Superior Completo"],
            marital_statuses: ["Solteiro(a)"],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      if (init?.method === "POST") {
        postCall += 1;
        if (postCall === 1) {
          return new Response(
            JSON.stringify({
              detail: "CPF/CNPJ já cadastrado. Solicite ao atendente para vincular seu cadastro.",
            }),
            { status: 409, headers: { "Content-Type": "application/json" } }
          );
        }
        return new Response(
          JSON.stringify({
            status: "registered",
            person_id: "pes-pub-1",
            name: "Ana Paula Silva",
            person_type: "PF",
            doc_num: "52998224725",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        );
      }
      return new Response("{}", { status: 404 });
    });

    vi.stubGlobal("fetch", fetchMock);

    render(<PessoasPublicAutoCadastroPage token="tok-pub-1" />);

    expect(await screen.findByText("Construtora Beta")).toBeInTheDocument();
    expect(screen.getByText(/Cliente · Contato/)).toBeInTheDocument();

    // Prefill do contato e nome sugerido
    expect(screen.getByDisplayValue("Ana Paula")).toBeInTheDocument();
    expect(screen.getByLabelText("WhatsApp ou Celular")).toHaveValue("(31) 98888-7777");

    // Seção "Dados adicionais (opcional)" inicia recolhida
    const toggleBtn = screen.getByRole("button", { name: "Dados adicionais (opcional)" });
    expect(toggleBtn).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByPlaceholderText("RG")).toBeNull();
    await user.click(toggleBtn);
    expect(toggleBtn).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByPlaceholderText("RG")).toBeInTheDocument();

    // CPF inválido exibe alerta imediato
    const docInput = screen.getByLabelText("CPF ou CNPJ");
    await user.type(docInput, "12345678900");
    expect(await screen.findByRole("alert")).toHaveTextContent(/CPF ou CNPJ inválido/i);

    // Preenche CPF válido, nome e e-mail obrigatório
    await user.clear(docInput);
    await user.type(docInput, "52998224725");
    await user.type(screen.getByLabelText("Nome Completo"), "Ana Paula Silva");
    await user.type(screen.getByLabelText("E-mail Principal"), "ana@beta.com.br");

    // 1º envio -> 409 duplicado exibido com role="alert"
    await user.click(screen.getByRole("button", { name: "Concluir Cadastro" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/CPF\/CNPJ já cadastrado/i);

    // 2º envio -> sucesso e link único encerrado
    await user.click(screen.getByRole("button", { name: "Concluir Cadastro" }));
    expect(
      await screen.findByText("Seu cadastro foi realizado com sucesso!")
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Este link de uso único foi encerrado/i)
    ).toBeInTheDocument();
  });

  it("exibe estado de link indisponível quando API retorna 410 Gone", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(
          JSON.stringify({ detail: "Este link de auto-cadastro foi revogado pelo atendente." }),
          { status: 410, headers: { "Content-Type": "application/json" } }
        )
      )
    );

    render(<PessoasPublicAutoCadastroPage token="tok-revoked" />);

    expect(await screen.findByText("Link de Auto-Cadastro Indisponível")).toBeInTheDocument();
    expect(
      screen.getByText("Este link de auto-cadastro foi revogado pelo atendente.")
    ).toBeInTheDocument();
  });
});
