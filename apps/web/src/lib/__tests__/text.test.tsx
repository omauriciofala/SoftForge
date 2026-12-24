import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Input } from "@/components/ui/input";
import { SearchableSelect } from "@/components/ui/searchable-select";
import {
  matchesSearchText,
  normalizeSearchText,
  normalizeUppercaseText,
  toUppercaseInputValue,
} from "../text";

describe("TW6-N2H — Escrita de imprensa (uppercase) e busca sem acento/cedilha", () => {
  it("normaliza textos em CAIXA ALTA preservando acentos PT-BR e ç", () => {
    expect(toUppercaseInputValue("joão da conceição ")).toBe("JOÃO DA CONCEIÇÃO ");
    expect(normalizeUppercaseText("  joão   da conceição ")).toBe("JOÃO DA CONCEIÇÃO");
    expect(normalizeUppercaseText("água & café açailândia")).toBe("ÁGUA & CAFÉ AÇAILÂNDIA");
    expect(normalizeUppercaseText(null)).toBe("");
  });

  it("normaliza busca de forma bidirecional sem acento e com ç = c", () => {
    expect(normalizeSearchText("JOÃO DA CONCEIÇÃO")).toBe("joao da conceicao");
    expect(normalizeSearchText("Açailândia")).toBe("acailandia");
    expect(matchesSearchText("conceicao", "JOÃO DA CONCEIÇÃO")).toBe(true);
    expect(matchesSearchText("CONCEIÇÃO", "joao da conceicao")).toBe(true);
    expect(matchesSearchText("acailandia", "AÇAILÂNDIA")).toBe(true);
    expect(matchesSearchText("curitiba", "AÇAILÂNDIA")).toBe(false);
  });

  it("ClearableInput com prop uppercase converte em tempo real preservando acentos e respeita composição IME", async () => {
    const user = userEvent.setup();
    const Wrapper: React.FC = () => {
      const [val, setVal] = React.useState("");
      return (
        <ClearableInput
          uppercase
          aria-label="Nome Imprensa"
          value={val}
          onChange={(e) => setVal(e.target.value)}
          onClear={() => setVal("")}
        />
      );
    };

    render(<Wrapper />);
    const input = screen.getByLabelText("Nome Imprensa") as HTMLInputElement;
    expect(input).toHaveClass("uppercase");

    await user.type(input, "  joão   da conceição ");
    expect(input.value).toBe("  JOÃO   DA CONCEIÇÃO ");

    // Ao sair do campo (blur), limpa espaços extras mantendo CAIXA ALTA com acentos
    fireEvent.blur(input);
    expect(input.value).toBe("JOÃO DA CONCEIÇÃO");

    // Composição IME (dead-key) não interrompe a digitação até compositionEnd
    fireEvent.compositionStart(input);
    fireEvent.change(input, { target: { value: "ação" } });
    expect(input.value).toBe("ação");
    fireEvent.compositionEnd(input);
    expect(input.value).toBe("AÇÃO");
  });

  it("Input com prop uppercase converte em tempo real e normaliza no blur", async () => {
    const user = userEvent.setup();
    const Wrapper: React.FC = () => {
      const [val, setVal] = React.useState("");
      return (
        <Input
          uppercase
          aria-label="Campo Base"
          value={val}
          onChange={(e) => setVal(e.target.value)}
        />
      );
    };

    render(<Wrapper />);
    const input = screen.getByLabelText("Campo Base") as HTMLInputElement;
    await user.type(input, "são luís  ");
    expect(input.value).toBe("SÃO LUÍS  ");
    fireEvent.blur(input);
    expect(input.value).toBe("SÃO LUÍS");
  });

  it("SearchableSelect filtra opções sem acento e com ç = c bidirecionalmente", async () => {
    const user = userEvent.setup();
    render(
      <SearchableSelect
        placeholder="Selecionar pessoa"
        options={[
          { value: "1", label: "JOÃO DA CONCEIÇÃO", subtitle: "AÇAILÂNDIA - MA" },
          { value: "2", label: "MARIA CLARA", subtitle: "CURITIBA - PR" },
        ]}
      />
    );

    await user.click(screen.getByRole("combobox"));
    const searchBox = screen.getByPlaceholderText("Digite para filtrar...");

    await user.type(searchBox, "conceicao");
    expect(screen.getByText("JOÃO DA CONCEIÇÃO")).toBeInTheDocument();
    expect(screen.queryByText("MARIA CLARA")).not.toBeInTheDocument();

    await user.clear(searchBox);
    await user.type(searchBox, "acailandia");
    expect(screen.getByText("JOÃO DA CONCEIÇÃO")).toBeInTheDocument();
    expect(screen.queryByText("MARIA CLARA")).not.toBeInTheDocument();
  });
});
