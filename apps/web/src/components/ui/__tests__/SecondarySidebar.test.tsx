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

  it("exibe contadores apenas quando count > 0 com classes semânticas e sem bolinhas (.rounded-full)", () => {
    const { container } = render(
      <SecondarySidebar
        title="Tarefas"
        featureSlug="ia/tarefas"
        activeSubId="todas"
        onNavigate={vi.fn()}
        groups={[
          {
            id: "status-tarefa",
            label: "Estágios",
            items: [
              { id: "todas", title: "Todas" },
              { id: "entrevista", title: "Entrevista" },
              { id: "plano", title: "Plano" },
              { id: "execucao", title: "Execução" },
              { id: "homologacao", title: "Homologação" },
              { id: "concluidas", title: "Concluídas" },
              { id: "bloqueadas", title: "Bloqueadas" },
            ],
          },
        ]}
        itemCounters={{
          entrevista: {
            count: 2,
            className: "bg-sky-500/15 text-sky-700",
            title: "2 em Entrevista",
            testId: "subnav-dev-tasks-count-entrevista",
          },
          plano: {
            count: 3,
            className: "bg-primary/15 text-primary",
            title: "3 em Plano",
            testId: "subnav-dev-tasks-count-plano",
          },
          execucao: {
            count: 0,
            className: "bg-blue-500/15 text-blue-700",
            title: "0 em Execução",
            testId: "subnav-dev-tasks-count-execucao",
          },
          homologacao: {
            count: 1,
            className: "bg-amber-500/15 text-amber-700",
            title: "1 em Homologação",
            testId: "subnav-dev-tasks-count-homologacao",
          },
          bloqueadas: {
            count: 0,
            className: "bg-red-500/15 text-red-700",
            title: "0 Bloqueada(s)",
            testId: "subnav-dev-tasks-count-bloqueadas",
          },
        }}
      />
    );

    expect(container.querySelector(".rounded-full")).toBeNull();

    const entrevistaCounter = screen.getByTestId("subnav-dev-tasks-count-entrevista");
    expect(entrevistaCounter.textContent).toBe("2");
    expect(entrevistaCounter.className).toContain("bg-sky-500/15");
    expect(entrevistaCounter.getAttribute("title")).toBe("2 em Entrevista");

    const planoCounter = screen.getByTestId("subnav-dev-tasks-count-plano");
    expect(planoCounter.textContent).toBe("3");
    expect(planoCounter.className).toContain("bg-primary/15");

    const homologacaoCounter = screen.getByTestId("subnav-dev-tasks-count-homologacao");
    expect(homologacaoCounter.textContent).toBe("1");
    expect(homologacaoCounter.className).toContain("bg-amber-500/15");

    // Contadores zerados e itens sem contador ficam ocultos
    expect(screen.queryByTestId("subnav-dev-tasks-count-execucao")).toBeNull();
    expect(screen.queryByTestId("subnav-dev-tasks-count-bloqueadas")).toBeNull();
    expect(screen.getByRole("link", { name: "Todas" }).textContent).toBe("Todas");
    expect(screen.getByRole("link", { name: "Concluídas" }).textContent).toBe("Concluídas");
  });
});
