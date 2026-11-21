import { cleanup, render, screen } from "@testing-library/react";
import { IconUsers } from "@tabler/icons-react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SecondarySidebar } from "@/components/ui/secondary-sidebar";

describe("SecondarySidebar (<SecondarySidebar />) — Espaçamento entre seções e recuo esquerdo sem bolinhas", () => {
  afterEach(() => {
    cleanup();
  });

  it("aplica space-y-5 entre grupos, remove bolinhas (.rounded-full) e aplica recuo pl-4 em itens sem ícone", () => {
    const { container } = render(
      <SecondarySidebar
        title="Design.md & UI"
        featureSlug="design"
        activeSubId="design-md"
        onNavigate={vi.fn()}
        groups={[
          {
            id: "fundamentos",
            label: "1. Fundamentos & Tokens",
            items: [
              { id: "design-md", title: "DESIGN.md & Regras IA" },
              { id: "wireframe", title: "Wireframe & Esqueleto" },
            ],
          },
          {
            id: "formularios",
            label: "2. Formulários & Inputs",
            items: [{ id: "formularios-inputs", title: "Formulários & Inputs" }],
          },
        ]}
      />
    );

    const nav = container.querySelector("nav");
    expect(nav).toBeTruthy();
    expect(nav?.className).toContain("space-y-5");

    expect(container.querySelector(".rounded-full")).toBeNull();

    const activeLink = screen.getByRole("link", { name: "DESIGN.md & Regras IA" });
    const inactiveLink = screen.getByRole("link", { name: "Wireframe & Esqueleto" });

    expect(activeLink.className).toContain("pl-4");
    expect(activeLink.className).toContain("pr-2.5");
    expect(activeLink.className).toContain("border-l-2");
    expect(activeLink.className).toContain("text-primary");

    expect(inactiveLink.className).toContain("pl-4");
    expect(inactiveLink.className).toContain("pr-2.5");
  });

  it("preserva ícones @tabler/icons-react com px-2.5 quando declarados no subNav (sem bolinhas)", () => {
    const { container } = render(
      <SecondarySidebar
        title="Usuários"
        featureSlug="pes/usuarios"
        activeSubId="membros"
        onNavigate={vi.fn()}
        groups={[
          {
            id: "usuarios-acesso",
            label: "Usuários & Acesso",
            items: [
              { id: "membros", title: "Usuários Ativos", icon: IconUsers },
            ],
          },
        ]}
      />
    );

    expect(container.querySelector(".rounded-full")).toBeNull();
    const link = screen.getByRole("link", { name: "Usuários Ativos" });
    expect(link.className).toContain("px-2.5");
    expect(link.className).not.toContain("pl-4");
    expect(link.querySelector("svg")).toBeTruthy();
  });
});
