/**
 * Utilitários compartilhados de escrita de imprensa (CAIXA ALTA preservando acentos PT-BR)
 * e busca insensível a acentos, cedilha (ç = c) e caixa.
 */

export function toUppercaseInputValue(value: string | null | undefined): string {
  return (value ?? "").toLocaleUpperCase("pt-BR");
}

export function normalizeUppercaseText(value: string | null | undefined): string {
  return (value ?? "").trim().replace(/\s+/g, " ").toLocaleUpperCase("pt-BR");
}

export function normalizeSearchText(value: string | null | undefined): string {
  return (value ?? "")
    .trim()
    .replace(/\s+/g, " ")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase();
}

export function matchesSearchText(
  query: string | null | undefined,
  ...values: Array<string | number | null | undefined>
): boolean {
  const needle = normalizeSearchText(query);
  if (!needle) return true;
  return values.some((val) => {
    if (val === null || val === undefined) return false;
    return normalizeSearchText(String(val)).includes(needle);
  });
}
