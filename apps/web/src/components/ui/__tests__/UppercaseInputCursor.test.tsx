import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import * as React from "react";
import { describe, expect, it, vi } from "vitest";
import { ClearableInput } from "../clearable-input";
import { Input } from "../input";

describe.each([
  ["ClearableInput", ClearableInput],
  ["Input", Input],
])("%s em maiúsculas", (_nome, Campo) => {
  function Formulario() {
    const [valor, setValor] = React.useState("");
    return <Campo uppercase aria-label="Nome" value={valor} onChange={(e) => setValor(e.target.value)} />;
  }

  it("mantém o espaço quando a próxima tecla chega antes do quadro do navegador", async () => {
    const quadros: FrameRequestCallback[] = [];
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => quadros.push(cb));
    const user = userEvent.setup();
    render(<Formulario />);
    const campo = screen.getByLabelText("Nome") as HTMLInputElement;

    await user.type(campo, "ana ");
    act(() => quadros.splice(0).forEach((cb) => cb(0)));
    await user.keyboard("lima");

    expect(campo.value).toBe("ANA LIMA");
  });

  it("mantém o cursor no lugar ao digitar no meio do texto", async () => {
    const quadros: FrameRequestCallback[] = [];
    vi.spyOn(window, "requestAnimationFrame").mockImplementation((cb) => quadros.push(cb));
    const user = userEvent.setup();
    render(<Formulario />);
    const campo = screen.getByLabelText("Nome") as HTMLInputElement;

    await user.type(campo, "ana lima");
    await user.type(campo, "x", { initialSelectionStart: 3, initialSelectionEnd: 3 });
    act(() => quadros.splice(0).forEach((cb) => cb(0)));

    expect(campo.value).toBe("ANAX LIMA");
    expect(campo.selectionStart).toBe(4);
  });
});
