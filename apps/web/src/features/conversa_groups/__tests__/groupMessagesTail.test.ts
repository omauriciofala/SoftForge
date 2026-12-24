import { describe, expect, it } from "vitest";

import { mergeGroupMessagesTail } from "../groupMessagesTail";

const msg = (id: string, minute: number) => ({
  id,
  created_at: `2026-12-24T10:${String(minute).padStart(2, "0")}:00Z`,
});

describe("mergeGroupMessagesTail", () => {
  it("mantém o histórico anterior e substitui o trecho da cauda", () => {
    const previous = [msg("a", 1), msg("b", 2), msg("c", 3), msg("d", 4)];
    const tail = [msg("c", 3), msg("e", 5)]; // "d" foi apagada; "e" é nova
    expect(mergeGroupMessagesTail(previous, tail, 2).map((m) => m.id)).toEqual(["a", "b", "c", "e"]);
  });

  it("usa a cauda inteira quando ela é menor que o limite (histórico completo)", () => {
    const previous = [msg("a", 1), msg("b", 2)];
    expect(mergeGroupMessagesTail(previous, [msg("b", 2)], 5).map((m) => m.id)).toEqual(["b"]);
  });

  it("usa a cauda quando ainda não há histórico carregado", () => {
    expect(mergeGroupMessagesTail([], [msg("x", 9), msg("y", 10)], 2).map((m) => m.id)).toEqual(["x", "y"]);
  });
});
