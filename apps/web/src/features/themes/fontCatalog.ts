/**
 * Catálogo de fontes do workspace.
 *
 * As stacks abaixo são validadas também no backend
 * (`apps/api/src/slices/themes/service.py` → `FONT_FAMILY_CATALOG`).
 * Ao adicionar uma fonte, atualize os dois lados e o manifesto
 * `themes/default-react/softforge-theme.json`.
 */

export type FontSlotId = "body" | "menu" | "heading" | "mono";

export interface FontOption {
  id: string;
  label: string;
  stack: string;
  kind: "sans" | "mono";
  description: string;
}

export const FONT_OPTIONS: FontOption[] = [
  {
    id: "inter",
    label: "Inter",
    stack: '"Inter", system-ui, -apple-system, sans-serif',
    kind: "sans",
    description: "Fonte geométrica da marca, com boa legibilidade em telas densas.",
  },
  {
    id: "system",
    label: "System UI",
    stack: 'system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
    kind: "sans",
    description: "Fonte nativa do sistema operacional, sem download adicional.",
  },
  {
    id: "victor-mono",
    label: "Victor Mono",
    stack: '"Victor Mono", ui-monospace, SFMono-Regular, Menlo, monospace',
    kind: "mono",
    description: "Fonte de programação com itálico cursivo e alta densidade.",
  },
  {
    id: "mono",
    label: "Monospace",
    stack: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
    kind: "mono",
    description: "Monoespaçada nativa do sistema, ideal para dados técnicos.",
  },
];

export interface FontSlot {
  id: FontSlotId;
  label: string;
  description: string;
  cssVar: string;
  defaultFontId: string;
}

export const FONT_SLOTS: FontSlot[] = [
  {
    id: "body",
    label: "Corpo / Global",
    description: "Textos corridos, formulários, tabelas e cards.",
    cssVar: "--sf-font-family",
    defaultFontId: "inter",
  },
  {
    id: "menu",
    label: "Menus & Navegação",
    description: "Sidebar principal, sub-sidebar, abas e breadcrumbs.",
    cssVar: "--sf-font-family-menu",
    defaultFontId: "inter",
  },
  {
    id: "heading",
    label: "Títulos & Destaques",
    description: "Títulos de página, cards e modais.",
    cssVar: "--sf-font-family-heading",
    defaultFontId: "inter",
  },
  {
    id: "mono",
    label: "Código & Dados",
    description: "IDs, timestamps, valores técnicos e blocos de código.",
    cssVar: "--sf-font-family-mono",
    defaultFontId: "mono",
  },
];

export function resolveFontStack(fontId: string | null | undefined): string {
  const found = FONT_OPTIONS.find((option) => option.id === fontId);
  return found?.stack ?? FONT_OPTIONS[0].stack;
}

export function resolveFontId(
  stack: string | null | undefined,
  fallbackId: string = "inter"
): string {
  if (!stack) return fallbackId;
  const normalized = stack.trim();
  const found = FONT_OPTIONS.find(
    (option) => option.stack === normalized || option.id === normalized
  );
  return found?.id ?? fallbackId;
}

export function resolveFontSlotsFromTypography(
  typography: Record<string, string> | null | undefined
): Record<FontSlotId, string> {
  const tp = typography ?? {};
  const body = resolveFontId(tp.font_family, "inter");
  return {
    body,
    menu: resolveFontId(tp.font_family_menu ?? tp.font_family, body),
    heading: resolveFontId(tp.font_family_heading ?? tp.font_family, body),
    mono: resolveFontId(tp.font_family_mono, "mono"),
  };
}

export function buildTypographyOverride(
  slots: Record<FontSlotId, string>
): Record<string, string> {
  return {
    font_family: resolveFontStack(slots.body),
    font_family_menu: resolveFontStack(slots.menu),
    font_family_heading: resolveFontStack(slots.heading),
    font_family_mono: resolveFontStack(slots.mono),
  };
}
