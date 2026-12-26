import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { RouterProvider } from "@/core/router";
import { DashboardLayout } from "@/features/dashboard/DashboardLayout";
import {
  getRegisteredApps,
  getRegisteredFeatures,
  groupSidebarNavItems,
} from "@/features/registry";
import { AXIOS_INSTANCE } from "@/lib/api-client";

const mockWs = {
  id: "ws-sidebar-sec-1",
  name: "SoftForge",
  slug: "softforge",
  owner_id: "user-1",
  role: "owner" as const,
  created_at: "2026-11-20T10:00:00Z",
};

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
    setActiveWorkspace: vi.fn(),
    createWorkspace: vi.fn(),
  }),
}));

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "user-1", full_name: "Owner Teste", email: "owner@sf.com" },
    logout: vi.fn(),
  }),
}));

vi.mock("@/core/theme", () => ({
  useTheme: () => ({ activeTheme: null }),
}));

vi.mock("@/core/i18n", () => ({
  LanguageSwitcher: () => <div data-testid="mock-lang-switcher" />,
}));

vi.mock("@/features/notifications/NotificationBell", () => ({
  NotificationBell: () => <div data-testid="mock-notif-bell" />,
}));

function getSidebarSectionsForApp(appId: string) {
  const apps = getRegisteredApps(getRegisteredFeatures());
  const app = apps.find((a) => a.id === appId);
  const visible = (app?.features || []).filter((f) => f.showInSidebar !== false);
  return groupSidebarNavItems(visible);
}

describe("PrimarySidebarSections — Seções semânticas por objetivos (ZONA 1.3)", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    vi.spyOn(AXIOS_INSTANCE, "get").mockImplementation(async (url: string) => {
      if (url.includes("/session-tabs")) {
        return { data: { tabs: [] } } as never;
      }
      if (url.includes("/dev-tasks")) {
        return { data: { items: [], total: 0 } } as never;
      }
      return { data: [] } as never;
    });
    vi.spyOn(AXIOS_INSTANCE, "put").mockResolvedValue({ data: {} } as never);
  });

  afterEach(() => {
    cleanup();
  });

  it("agrupa exatamente as seções semânticas de todos os Apps densos e mantém Home/Tickets sem rótulos", () => {
    expect(groupSidebarNavItems([])).toEqual([]);

    const email = getSidebarSectionsForApp("email");
    expect(
      email.map((s) => ({
        label: s.label,
        ids: s.items.map((i) => i.id),
      }))
    ).toEqual([
      {
        label: "Caixas",
        ids: ["webmail", "webmail_shared", "webmail_starred", "webmail_sent", "webmail_drafts"],
      },
      {
        label: "Organização",
        ids: ["webmail_archive", "webmail_spam", "webmail_trash", "webmail_contacts"],
      },
    ]);

    const agentico = getSidebarSectionsForApp("agentico");
    expect(
      agentico.map((s) => ({
        label: s.label,
        ids: s.items.map((i) => i.id),
      }))
    ).toEqual([
      { label: "Orquestração", ids: ["solicitacoes", "dev_tasks", "projects"] },
      {
        label: "Plataforma IA",
        ids: [
          "ai_providers",
          "ai_assistants",
          "ai_prompts",
          "skills",
          "knowledge",
          "mcp",
        ],
      },
      {
        label: "Agentes",
        ids: ["terminal_agy", "terminal_claude", "terminal_codex", "terminal_opencode"],
      },
      { label: "Agentes Autônomos", ids: ["terminal_hermes"] },
      { label: "Operação", ids: ["terminal", "terminal_comandos", "terminal_perfis"] },
    ]);

    const core = getSidebarSectionsForApp("core");
    expect(
      core.map((s) => ({
        label: s.label,
        ids: s.items.map((i) => i.id),
      }))
    ).toEqual([
      {
        label: "Integrações",
        ids: ["webhooks", "apikeys"],
      },
      { label: "Governança", ids: ["audit"] },
      {
        label: "Identidade & UI",
        ids: ["company", "themes"],
      },
    ]);

    const design = getSidebarSectionsForApp("design");
    expect(
      design.map((s) => ({
        label: s.label,
        ids: s.items.map((i) => i.id),
      }))
    ).toEqual([
      {
        label: "Sistemas de Design",
        ids: ["design_system", "suico_design"],
      },
      {
        label: "Laboratório",
        ids: ["design_prototypes"],
      },
    ]);

    const conta = getSidebarSectionsForApp("conta");
    expect(
      conta.map((s) => ({
        label: s.label,
        ids: s.items.map((i) => i.id),
      }))
    ).toEqual([
      {
        label: "Identidade",
        ids: ["profile", "profile_feed"],
      },
      {
        label: "Conta & Acesso",
        ids: ["profile_address", "profile_security", "billing"],
      },
    ]);

    const conversa = getSidebarSectionsForApp("conversa");
    expect(
      conversa.map((s) => ({
        label: s.label,
        ids: s.items.map((i) => i.id),
      }))
    ).toEqual([
      {
        label: "Atendimento",
        ids: ["conversa_inbox", "conversa_groups", "conversa_social"],
      },
      {
        label: "Comercial",
        ids: ["conversa_pipeline", "conversa_contacts", "conversa_bookings"],
      },
      { label: "Inteligência", ids: ["conversa_results"] },
    ]);

    const suprimentos = getSidebarSectionsForApp("suprimentos");
    expect(
      suprimentos.map((s) => ({
        label: s.label,
        ids: s.items.map((i) => i.id),
      }))
    ).toEqual([
      {
        label: "Operação",
        ids: [
          "suprimentos_saldos",
          "suprimentos_movimentacoes",
          "suprimentos_inventario",
          "suprimentos_seriais",
        ],
      },
      {
        label: "Catálogo & Auditoria",
        ids: [
          "suprimentos_materiais",
          "suprimentos_servicos",
          "suprimentos_auditoria_rfo",
        ],
      },
    ]);

    const arquivos = getSidebarSectionsForApp("arquivos");
    expect(
      arquivos.map((s) => ({
        label: s.label,
        ids: s.items.map((i) => i.id),
      }))
    ).toEqual([
      {
        label: "Acervo",
        ids: [
          "arquivos_inicio",
          "arquivos_acervo",
          "arquivos_modulos",
          "storage",
        ],
      },
      {
        label: "Governança",
        ids: ["arquivos_nuvem", "arquivos_links", "arquivos_lixeira"],
      },
    ]);

    const pessoas = getSidebarSectionsForApp("pessoas");
    expect(
      pessoas.map((s) => ({
        label: s.label,
        ids: s.items.map((i) => i.id),
      }))
    ).toEqual([
      {
        label: "Cadastro Único",
        ids: [
          "pessoas_todas",
          "pessoas_clientes",
          "pessoas_fornecedores",
          "pessoas_colaboradores",
          "pessoas_contatos",
        ],
      },
      { label: "Acesso", ids: ["members"] },
    ]);

    const toolbox = getSidebarSectionsForApp("toolbox");
    expect(
      toolbox.map((s) => ({
        label: s.label,
        ids: s.items.map((i) => i.id),
      }))
    ).toEqual([
      { label: "Migrações", ids: ["toolbox", "toolbox_conexoes"] },
      { label: "Consultas", ids: ["brasilapi"] },
    ]);

    const financas = getSidebarSectionsForApp("financas");
    expect(
      financas.map((s) => ({
        label: s.label,
        ids: s.items.map((i) => i.id),
      }))
    ).toEqual([
      { label: "Visão Geral", ids: ["financas_overview"] },
      { label: "Caixa", ids: ["financas_entries", "financas_cash_flow", "financas_statement"] },
      { label: "Contas", ids: ["financas_payables", "financas_receivables"] },
    ]);

    const home = getSidebarSectionsForApp("home");
    expect(home).toHaveLength(1);
    expect(home[0].label).toBeUndefined();
    expect(home[0].items.map((i) => i.id)).toEqual(["startpage", "ai_chat"]);

    const tickets = getSidebarSectionsForApp("tickets");
    expect(tickets).toHaveLength(1);
    expect(tickets[0].label).toBeUndefined();
    expect(tickets[0].items.map((i) => i.id)).toEqual([
      "tickets_chamados",
      "tickets_tarefas",
      "tickets_acionamentos",
      "tickets_pops",
      "rdo_obras",
    ]);
  });

  it("não redireciona rota removida /obras/painel para /tkt/obras, caindo no fallback padrão /home/inicio", async () => {
    window.history.replaceState(null, "", "/obras/painel");

    render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );

    await waitFor(() => {
      expect(window.location.pathname).toBe("/home/inicio");
    });
  });

  it("renderiza as 4 seções no App Agêntico aberto e lista contínua sem divisores quando recolhido (w-14)", () => {
    window.history.replaceState(null, "", "/ia/tarefas/todas");

    render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );

    const sidebarAside = screen.getByRole("complementary", {
      name: "Navegação principal",
    });
    const sectionLabels = within(sidebarAside)
      .getAllByTestId("primary-sidebar-section-label")
      .map((el) => el.textContent);

    expect(sectionLabels).toEqual([
      "Orquestração",
      "Plataforma IA",
      "Agentes",
      "Agentes Autônomos",
      "Operação",
    ]);

    // Garante Gemini simplificado na seção Agentes (rota /ia/agy mantida) e Hermes em Agentes Autônomos
    const geminiLink = within(sidebarAside).getByRole("link", { name: /^Gemini$/i });
    expect(geminiLink.getAttribute("href")).toBe("/ia/agy");
    expect(within(sidebarAside).getByRole("link", { name: /^Claude$/i })).toBeInTheDocument();
    expect(within(sidebarAside).getByRole("link", { name: /^Codex$/i })).toBeInTheDocument();
    expect(within(sidebarAside).getByRole("link", { name: /^OpenCode$/i })).toBeInTheDocument();
    expect(within(sidebarAside).getByRole("link", { name: /^Hermes$/i })).toBeInTheDocument();

    // Recolhe a Sidebar Principal: deve ocultar rótulos de seção e NÃO renderizar divisores horizontais
    fireEvent.click(
      screen.getByRole("button", { name: "Recolher barra lateral principal" })
    );

    expect(
      within(sidebarAside).queryAllByTestId("primary-sidebar-section-label")
    ).toHaveLength(0);
    const navEl = sidebarAside.querySelector("nav");
    expect(navEl).not.toBeNull();
    expect(navEl?.querySelectorAll("hr")).toHaveLength(0);
    expect(within(sidebarAside).queryAllByRole("separator")).toHaveLength(0);
    expect(
      within(sidebarAside).getByRole("link", { name: "Gemini" }).getAttribute("href")
    ).toBe("/ia/agy");
  });

  it("renderiza as 3 seções no App SoftForge (core), oculta cabeçalhos em Home/Tickets e exibe Minha Conta (2 seções, 5 itens owner / 4 itens member)", () => {
    window.history.replaceState(null, "", "/hooks");

    const { unmount } = render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );

    const coreAside = screen.getByRole("complementary", {
      name: "Navegação principal",
    });
    expect(
      within(coreAside)
        .getAllByTestId("primary-sidebar-section-label")
        .map((el) => el.textContent)
    ).toEqual([
      "Integrações",
      "Governança",
      "Identidade & UI",
    ]);

    const coreLinks = within(coreAside)
      .getAllByRole("link")
      .map((el) => ({
        text: el.textContent?.trim(),
        href: el.getAttribute("href"),
      }));
    const empresaIdx = coreLinks.findIndex((item) => item.href === "/empresa");
    const temasIdx = coreLinks.findIndex((item) => item.href === "/temas");
    expect(empresaIdx).toBeGreaterThan(-1);
    expect(temasIdx).toBeGreaterThan(empresaIdx);
    expect(coreLinks[empresaIdx]?.text).toBe("Empresa");

    // Clicar no rodapé da sidebar deve abrir/navegar para o App Minha Conta (/conta/perfil)
    const footerAccountLink = within(coreAside).getByTitle("Abrir Minha Conta (/conta/perfil)");
    fireEvent.click(footerAccountLink);
    expect(window.location.pathname).toBe("/conta/perfil");
    unmount();

    // Em /conta/perfil (owner): 2 seções (Identidade, Conta & Acesso), 5 itens e zero SecondarySidebar
    window.history.replaceState(null, "", "/conta/perfil");
    const contaOwnerRender = render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    const contaAside = screen.getByRole("complementary", {
      name: "Navegação principal",
    });
    expect(
      within(contaAside)
        .getAllByTestId("primary-sidebar-section-label")
        .map((el) => el.textContent)
    ).toEqual(["Identidade", "Conta & Acesso"]);
    expect(within(contaAside).getByRole("link", { name: "Pagamentos" })).toBeTruthy();
    expect(screen.queryByRole("complementary", { name: /Sub-navegação|Navegação secundária/i })).toBeNull();
    contaOwnerRender.unmount();

    // Em /hooks (member): Empresa continua visível na sidebar do App SoftForge
    const previousRole = mockWs.role;
    (mockWs as { role: string }).role = "member";
    window.history.replaceState(null, "", "/hooks");
    const coreMemberRender = render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    const coreMemberAside = screen.getByRole("complementary", {
      name: "Navegação principal",
    });
    expect(
      within(coreMemberAside).getByRole("link", { name: "Empresa" }).getAttribute("href")
    ).toBe("/empresa");
    coreMemberRender.unmount();

    // Em /conta/perfil (member): oculta Pagamentos
    window.history.replaceState(null, "", "/conta/perfil");
    const contaMemberRender = render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    const memberAside = screen.getByRole("complementary", {
      name: "Navegação principal",
    });
    expect(within(memberAside).queryByRole("link", { name: "Pagamentos" })).toBeNull();
    expect(within(memberAside).getByRole("link", { name: "Meu Feed" })).toBeTruthy();
    contaMemberRender.unmount();
    (mockWs as { role: string }).role = previousRole;

    window.history.replaceState(null, "", "/home/inicio");
    const homeRender = render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    const homeAside = screen.getByRole("complementary", {
      name: "Navegação principal",
    });
    expect(
      within(homeAside).queryAllByTestId("primary-sidebar-section-label")
    ).toHaveLength(0);
    homeRender.unmount();

    for (const companyOrLegacyPath of [
      "/empresa",
      "/tenant",
      "/identidade",
      "/personalizacao",
      "/conta/empresa",
    ]) {
      window.history.replaceState(null, "", companyOrLegacyPath);
      const companyRender = render(
        <RouterProvider>
          <DashboardLayout />
        </RouterProvider>
      );
      expect(window.location.pathname).toBe("/empresa");
      expect(window.location.hash).toBe("");
      companyRender.unmount();
    }

    window.history.replaceState(null, "", "/design/design-md");
    const designLegacyDefaultRender = render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    expect(window.location.pathname).toBe("/d/sf-design");
    designLegacyDefaultRender.unmount();

    window.history.replaceState(null, "", "/design/wireframe");
    const designLegacySubRender = render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    expect(window.location.pathname).toBe("/d/sf-design/wireframe");
    designLegacySubRender.unmount();

    window.history.replaceState(null, "", "/tkt/chamados");
    render(
      <RouterProvider>
        <DashboardLayout />
      </RouterProvider>
    );
    const tktAside = screen.getByRole("complementary", {
      name: "Navegação principal",
    });
    expect(
      within(tktAside).queryAllByTestId("primary-sidebar-section-label")
    ).toHaveLength(0);
  });
});
