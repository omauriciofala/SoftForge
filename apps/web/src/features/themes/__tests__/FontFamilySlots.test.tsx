import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FontFamilySlots } from "../components/FontFamilySlots";
import {
  buildTypographyOverride,
  resolveFontSlotsFromTypography,
} from "../fontCatalog";

describe("FontFamilySlots — seleção de fonte por região", () => {
  afterEach(() => {
    cleanup();
  });

  it("renderiza os 4 slots e dispara onChange ao escolher uma fonte", async () => {
    const onChange = vi.fn();
    render(
      <FontFamilySlots
        value={{ body: "inter", menu: "inter", heading: "inter", mono: "mono" }}
        onChange={onChange}
      />
    );

    expect(screen.getByText("Corpo / Global")).toBeInTheDocument();
    expect(screen.getByText("Menus & Navegação")).toBeInTheDocument();
    expect(screen.getByText("Títulos & Destaques")).toBeInTheDocument();
    expect(screen.getByText("Código & Dados")).toBeInTheDocument();

    const comboboxes = screen.getAllByRole("combobox");
    expect(comboboxes).toHaveLength(4);

    await userEvent.click(comboboxes[0]);
    await userEvent.click(screen.getByRole("button", { name: /Victor Mono/i }));

    expect(onChange).toHaveBeenCalledWith("body", "victor-mono");
  });

  it("exibe a prévia usando as variáveis CSS de cada região", () => {
    const { container } = render(
      <FontFamilySlots
        value={{ body: "inter", menu: "inter", heading: "inter", mono: "mono" }}
        onChange={vi.fn()}
      />
    );

    const preview = Array.from(container.querySelectorAll<HTMLElement>("div[style]")).filter(
      (el) => el.style.fontFamily.startsWith("var(--sf-font-family")
    );
    expect(preview.length).toBeGreaterThanOrEqual(4);
    const styleValues = preview.map((el) => el.style.fontFamily);
    expect(styleValues).toContain("var(--sf-font-family)");
    expect(styleValues).toContain("var(--sf-font-family-menu)");
    expect(styleValues).toContain("var(--sf-font-family-heading)");
    expect(styleValues).toContain("var(--sf-font-family-mono)");
  });

  it("resolveFontSlotsFromTypography preserva fallback mono e herda body corretamente", () => {
    expect(resolveFontSlotsFromTypography(undefined)).toEqual({
      body: "inter",
      menu: "inter",
      heading: "inter",
      mono: "mono",
    });

    expect(resolveFontSlotsFromTypography({ font_scale: "100%" })).toEqual({
      body: "inter",
      menu: "inter",
      heading: "inter",
      mono: "mono",
    });

    expect(
      resolveFontSlotsFromTypography({
        font_family: 'system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
      })
    ).toEqual({
      body: "system",
      menu: "system",
      heading: "system",
      mono: "mono",
    });
  });

  it("buildTypographyOverride gera as 4 stacks esperadas", () => {
    expect(
      buildTypographyOverride({
        body: "inter",
        menu: "system",
        heading: "inter",
        mono: "victor-mono",
      })
    ).toEqual({
      font_family: '"Inter", system-ui, -apple-system, sans-serif',
      font_family_menu: 'system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
      font_family_heading: '"Inter", system-ui, -apple-system, sans-serif',
      font_family_mono: '"Victor Mono", ui-monospace, SFMono-Regular, Menlo, monospace',
    });
  });
});
