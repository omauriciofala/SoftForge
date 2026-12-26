import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DesignPrototypesView } from "../DesignPrototypesView";

let mockSegments = ["d", "prototipos"];

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: `/${mockSegments.join("/")}`,
    search: "",
    segments: mockSegments,
    navigate: vi.fn(),
  }),
}));

describe("DesignPrototypesView — Laboratório de Protótipos (/d/prototipos)", () => {
  beforeEach(() => {
    mockSegments = ["d", "prototipos"];
  });

  it("renderiza a listagem mockada de Solicitações com filtros de status e busca", () => {
    render(<DesignPrototypesView />);

    expect(screen.getByTestId("proto-sol-list")).toBeInTheDocument();
    expect(screen.getByTestId("proto-sol-row-SOL-0001")).toBeInTheDocument();
    expect(screen.getByTestId("proto-sol-row-SOL-0002")).toBeInTheDocument();
    expect(screen.getByTestId("proto-sol-row-SOL-0003")).toBeInTheDocument();
    expect(screen.getByTestId("proto-sol-row-SOL-0004")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Convertidas/i }));
    expect(screen.getByTestId("proto-sol-row-SOL-0003")).toBeInTheDocument();
    expect(screen.queryByTestId("proto-sol-row-SOL-0001")).toBeNull();
  });

  it("abre modal Nova Solicitação com Projeto obrigatório, comenta na conversa e gera tarefas Expressa e Completa", () => {
    render(<DesignPrototypesView />);

    fireEvent.click(screen.getByRole("button", { name: /Nova Solicitação/i }));
    const titleInput = screen.getByPlaceholderText(
      /Ex\.: Melhorar visualização das fotos do RDO/i
    );
    fireEvent.change(titleInput, {
      target: { value: "Validar filtro rápido de projetos" },
    });
    fireEvent.click(screen.getByTestId("proto-create-submit-btn"));

    expect(screen.getByTestId("proto-sol-detail")).toBeInTheDocument();
    expect(
      screen.getByText(/SOL-0005 · Validar filtro rápido de projetos/i)
    ).toBeInTheDocument();

    // Publica comentário simulando Agente IA
    fireEvent.click(screen.getByRole("button", { name: "Agente" }));
    const textarea = screen.getByPlaceholderText(/Escreva um comentário/i);
    fireEvent.change(textarea, {
      target: { value: "Diagnóstico técnico pronto para Via Expressa." },
    });
    fireEvent.click(screen.getByRole("button", { name: /Comentar/i }));

    expect(
      within(screen.getByTestId("proto-sol-thread")).getByText(
        /Diagnóstico técnico pronto para Via Expressa/i
      )
    ).toBeInTheDocument();

    // Gera Tarefa Expressa e conclui para validar fechamento automático
    fireEvent.click(screen.getByTestId("proto-generate-express-btn"));
    const linkedBlock = screen.getByTestId("proto-linked-tasks");
    expect(within(linkedBlock).getByText("DSG-227")).toBeInTheDocument();

    fireEvent.click(within(linkedBlock).getByRole("button", { name: /Concluir/i }));
    expect(
      within(screen.getByTestId("proto-sol-thread")).getByText(
        /fechada automaticamente/i
      )
    ).toBeInTheDocument();
  });
});
