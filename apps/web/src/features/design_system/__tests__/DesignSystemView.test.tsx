import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DesignSystemView } from "@/features/design_system/DesignSystemView";

const mockWs = {
  id: "ws-design-1",
  name: "Workspace Design",
  slug: "ws-design",
  owner_id: "u-1",
  role: "owner" as const,
  created_at: "2026-11-01T00:00:00Z",
};

const mockNavigate = vi.fn();
let mockSegments: string[] = ["d", "sf-design"];

vi.mock("@/core/router", () => ({
  useRouter: () => ({
    pathname: `/${mockSegments.join("/")}`,
    search: "",
    segments: mockSegments,
    navigate: mockNavigate,
  }),
}));

vi.mock("@/features/workspaces/WorkspaceContext", () => ({
  useWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
  useOptionalWorkspaces: () => ({
    activeWorkspace: mockWs,
    workspaces: [mockWs],
  }),
}));

vi.mock("@/features/auth/AuthContext", () => ({
  useAuth: () => ({
    user: { id: "u-1", full_name: "Owner", email: "o@sf.com" },
  }),
}));

vi.mock("@/core/theme", () => ({
  useTheme: () => ({ activeTheme: null }),
}));

describe("DesignSystemView — Vitrine limpa e sem poluição textual", () => {
  beforeEach(() => {
    mockNavigate.mockReset();
    mockSegments = ["d", "sf-design"];
  });

  it("exibe apenas o documento DESIGN.md direto em /d/sf-design e redireciona /design/design-md e /design/wireframe (#155, BKF-EA4)", () => {
    const { container, unmount: unmountMain } = render(<DesignSystemView />);

    expect(screen.getAllByText("DESIGN.md").length).toBeGreaterThanOrEqual(1);
    expect(
      screen.getByText(/SoftForge — Design System & UI\/UX Specification/i)
    ).toBeInTheDocument();
    expect(screen.queryByText(/Opções do Tema & White-Labeling por Tenant/i)).toBeNull();
    expect(screen.queryByText(/Você está aqui/i)).toBeNull();
    expect(screen.queryByText(/Padrão Canônico Obrigatório/i)).toBeNull();
    expect(screen.queryByText(/Wireframe & Cotas do Esqueleto/i)).toBeNull();
    expect(screen.queryByText(/ZONA 1\.1 • BRAND/i)).toBeNull();
    expect(screen.queryByRole("button", { name: /Copiar DESIGN\.md/i })).toBeNull();
    expect(screen.queryByRole("button", { name: /Configurações do Slice/i })).toBeNull();
    expect(screen.queryByRole("button", { name: "Opções da página" })).toBeNull();
    expect(container.firstElementChild?.className || "").not.toContain("space-y-5");
    expect(mockNavigate).not.toHaveBeenCalled();
    unmountMain();

    mockSegments = ["design", "design-md"];
    const { unmount: unmountLegacyDefault } = render(<DesignSystemView />);
    expect(mockNavigate).toHaveBeenCalledWith("/d/sf-design", { replace: true });
    unmountLegacyDefault();

    mockNavigate.mockReset();
    mockSegments = ["design", "wireframe"];
    render(<DesignSystemView />);
    expect(mockNavigate).toHaveBeenCalledWith("/d/sf-design/wireframe", { replace: true });
  });

  it("exibe wireframe limpo e selecionável com molduras pai ZONA 1 e ZONA 2 (2.1/2.2), toggle do miolo da Zona 4 e <PageFullscreenMenu /> no CardHeader", () => {
    mockSegments = ["d", "sf-design", "wireframe"];
    const { container, unmount } = render(<DesignSystemView />);

    const wireframeTitle = screen.getByRole("heading", {
      name: /Wireframe & Cotas do Esqueleto/i,
    });
    const kebabBtn = screen.getByRole("button", { name: "Opções da página" });
    expect(wireframeTitle.parentElement?.contains(kebabBtn)).toBe(true);

    const blueprint = screen.getByTestId("wireframe-blueprint");
    const specTable = screen.getByTestId("wireframe-spec-table");

    // Texto 100% selecionável (zero select-none, select-text presente) e sem botões dentro do desenho
    expect(container.querySelector(".select-none")).toBeNull();
    expect(blueprint.className).toContain("select-text");
    expect(specTable.className).toContain("select-text");
    expect(within(blueprint).queryAllByRole("button")).toHaveLength(0);

    // Molduras pai ZONA 1 e ZONA 2 com sub-zonas 1.1..1.4 e 2.1..2.2
    const zone1 = screen.getByTestId("wireframe-zone-1");
    expect(within(zone1).getByText("ZONA 1 • Sidebar Principal")).toBeInTheDocument();
    expect(within(zone1).getByText("240px × 100vh")).toBeInTheDocument();
    expect(within(zone1).getByText("ZONA 1.1 • Brand")).toBeInTheDocument();
    expect(within(zone1).getByText("ZONA 1.2 • Workspace")).toBeInTheDocument();
    expect(within(zone1).getByText("ZONA 1.3 • Navegação")).toBeInTheDocument();
    expect(within(zone1).getByText("ZONA 1.4 • Rodapé")).toBeInTheDocument();

    const zone2 = screen.getByTestId("wireframe-zone-2");
    expect(within(zone2).getByText("ZONA 2 • Barra Superior")).toBeInTheDocument();
    expect(within(zone2).getByText("ZONA 2.1 • Topbar Global")).toBeInTheDocument();
    expect(within(zone2).getByText("ZONA 2.2 • Barra de Abas")).toBeInTheDocument();

    // Desenho ultra-limpo: sem classes Tailwind nem réguas de padding internas
    expect(blueprint.textContent || "").not.toMatch(
      /pt-4|px-6|pb-6|w-full max-w-none|workspace_members\.open_tabs|max-w-6xl/i
    );

    // Tabela técnica sincronizada com ZONA 2, ZONA 2.1, ZONA 2.2 e ZONA 1.2 alinhada à ZONA 2.2
    expect(within(specTable).getByText("ZONA 2")).toBeInTheDocument();
    expect(within(specTable).getByText("ZONA 2.1")).toBeInTheDocument();
    expect(within(specTable).getByText("ZONA 2.2")).toBeInTheDocument();
    expect(
      within(specTable).getByText("Seletor de Workspace (Alinhado à ZONA 2.2)")
    ).toBeInTheDocument();

    // Estado inicial: ZONA 4 limpa por padrão, sem ZONA 4.1–4.4 no desenho nem na tabela
    expect(within(blueprint).getByText("ZONA 4 • Área Útil (<main>)")).toBeInTheDocument();
    expect(within(specTable).getByText("ZONA 4")).toBeInTheDocument();
    for (const subZone of ["ZONA 4.1", "ZONA 4.2", "ZONA 4.3", "ZONA 4.4"]) {
      expect(within(blueprint).queryByText(new RegExp(subZone))).toBeNull();
      expect(within(specTable).queryByText(subZone)).toBeNull();
    }

    // Toggle Zona 4 • Miolo (4.1–4.4) exibe 4.1–4.4 no desenho e na tabela e volta a ocultar
    const zone4ToggleBtn = screen.getByRole("button", { name: /Zona 4 • Miolo \(4\.1–4\.4\)/i });
    fireEvent.click(zone4ToggleBtn);
    for (const subZone of ["ZONA 4.1", "ZONA 4.2", "ZONA 4.3", "ZONA 4.4"]) {
      expect(within(blueprint).getByText(new RegExp(subZone))).toBeInTheDocument();
      expect(within(specTable).getByText(subZone)).toBeInTheDocument();
    }
    fireEvent.click(zone4ToggleBtn);
    for (const subZone of ["ZONA 4.1", "ZONA 4.2", "ZONA 4.3", "ZONA 4.4"]) {
      expect(within(blueprint).queryByText(new RegExp(subZone))).toBeNull();
      expect(within(specTable).queryByText(subZone)).toBeNull();
    }

    // Simulação dos demais painéis continua funcionando normalmente e sem botões internos
    fireEvent.click(screen.getByRole("button", { name: /Recolhida \(56px\)/i }));
    expect(within(zone1).queryByText("ZONA 1.2 • Workspace")).toBeNull();
    expect(within(zone1).getByText("56px × 100vh")).toBeInTheDocument();
    expect(within(zone2).getByText(/calc\(100vw - 56px\) × 86px/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Zona 2\.2 • Barra de Abas \(38px\)/i }));
    expect(within(zone2).queryByText("ZONA 2.2 • Barra de Abas")).toBeNull();
    expect(within(zone2).getByText(/48px \(sem abas\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Zona 3 • Sub-Sidebar \(224px\)/i }));
    const zone3 = screen.getByTestId("wireframe-zone-3");
    expect(within(zone3).getByText("ZONA 3 • Sub-Sidebar")).toBeInTheDocument();
    expect(within(zone3).getByText("ZONA 3.1 • Busca")).toBeInTheDocument();
    expect(within(zone3).getByText("ZONA 3.2 • Sub-rotas")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Zona 5 • Drawer Auxiliar \(512px\)/i }));
    const zone5 = screen.getByTestId("wireframe-zone-5");
    expect(within(zone5).getByText("ZONA 5 • Drawer Auxiliar")).toBeInTheDocument();
    expect(within(zone5).getByText("ZONA 5.1 • Cadastros Auxiliares")).toBeInTheDocument();
    expect(within(zone5).getByText("ZONA 5.2 • Links & Módulos")).toBeInTheDocument();
    expect(within(blueprint).queryAllByRole("button")).toHaveLength(0);

    unmount();
  });

  it("renderiza /d/sf-design/topos-filtros com os 5 blocos interativos ao vivo e sem textos tutoriais", () => {
    mockSegments = ["d", "sf-design", "topos-filtros"];
    render(<DesignSystemView />);

    expect(screen.queryByText(/Regra Pétrea/i)).toBeNull();

    // 1. Sub-Sidebar interativa isolada
    const subSidebarFrame = screen.getByTestId("demo-secondary-sidebar-frame");
    expect(within(subSidebarFrame).getByRole("link", { name: /Visão Geral/i })).toBeInTheDocument();
    expect(
      within(subSidebarFrame).getByText("Painel consolidado da operação em campo")
    ).toBeInTheDocument();
    expect(within(subSidebarFrame).getByTestId("demo-subsidebar-counter-active")).toHaveTextContent(
      "18"
    );
    fireEvent.click(within(subSidebarFrame).getByRole("link", { name: /Pendências/i }));
    expect(within(subSidebarFrame).getByText("Itens aguardando validação do gestor")).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalled();

    const subSearch = within(subSidebarFrame).getByPlaceholderText("Filtrar seção...");
    fireEvent.change(subSearch, { target: { value: "Auditoria" } });
    expect(within(subSidebarFrame).getByRole("link", { name: /Auditoria/i })).toBeInTheDocument();
    expect(within(subSidebarFrame).queryByRole("link", { name: /Ordens Ativas/i })).toBeNull();

    // 2. Topos de Página & KPIs (Listagem vs Página Interna)
    const shellHeaderFrame = screen.getByTestId("demo-shell-header-frame");
    expect(within(shellHeaderFrame).getByRole("button", { name: "Nova" })).toBeInTheDocument();
    expect(within(shellHeaderFrame).getByText("Ordens registradas")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Página Interna" }));
    expect(within(shellHeaderFrame).getByText("ZONA 4.1 • 0px")).toBeInTheDocument();
    expect(within(shellHeaderFrame).queryByRole("button", { name: "Nova" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Listagem" }));
    expect(within(shellHeaderFrame).getByRole("button", { name: "Nova" })).toBeInTheDocument();

    // 3. ListingFilters 32px (Lista vs Grade ocultando ColumnSelector em Grade)
    const listingSection = screen.getByTestId("demo-listing-filters-section");
    const listToggleBtn = within(listingSection).getByRole("button", { name: "Lista" });
    const gridToggleBtn = within(listingSection).getByRole("button", { name: "Grade" });
    expect(listToggleBtn).toHaveAttribute("aria-pressed", "true");
    expect(
      within(listingSection).getByRole("button", { name: "Selecionar colunas da grade" })
    ).toBeInTheDocument();
    fireEvent.click(gridToggleBtn);
    expect(gridToggleBtn).toHaveAttribute("aria-pressed", "true");
    expect(listToggleBtn).toHaveAttribute("aria-pressed", "false");
    expect(
      within(listingSection).queryByRole("button", { name: "Selecionar colunas da grade" })
    ).toBeNull();
    expect(within(listingSection).getByTestId("demo-listing-grid-preview")).toBeInTheDocument();

    // 4. PeriodListingFilters 36px movido para topos-filtros
    expect(screen.getByTestId("period-listing-filters")).toBeInTheDocument();
    expect(screen.getByTestId("period-selector-trigger")).toHaveTextContent("Outubro de 2026");
    expect(screen.getByText("Total no período")).toBeInTheDocument();
    expect(screen.getByText(/Exemplo de Uso — <PeriodListingFilters \/>/i)).toBeInTheDocument();

    // 5. PageFullscreenMenu funcional no CardHeader
    const fullscreenHeading = screen.getByRole("heading", {
      name: /Tela Cheia \(<PageFullscreenMenu \/>\)/i,
    });
    const pageOptionsBtn = screen.getByRole("button", { name: "Opções da página" });
    expect(fullscreenHeading.parentElement?.contains(pageOptionsBtn)).toBe(true);
  });

  it("renderiza /d/sf-design/botoes-acoes focado em <Button /> sem Menu Kebab e com rótulos enxutos PT-BR", () => {
    mockSegments = ["d", "sf-design", "botoes-acoes"];
    render(<DesignSystemView />);

    expect(screen.getByText("Botões (<Button />)")).toBeInTheDocument();
    expect(screen.queryByText("Menu Kebab (<ActionMenu />)")).toBeNull();
    expect(screen.getByRole("button", { name: "Primária" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Secundária" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Auxiliar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Discreta" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Excluir" })).toBeInTheDocument();

    expect(screen.queryByText(/Regra Pétrea/i)).toBeNull();
    expect(screen.queryByText(/\(Default\)/i)).toBeNull();
    expect(screen.queryByText(/\(Outline\)/i)).toBeNull();
  });

  it("renderiza /d/sf-design/menus-acao com <ActionMenu /> Kebab e <ChevronActionMenu /> sem 'Regra Pétrea' nem frases tutoriais", () => {
    mockSegments = ["d", "sf-design", "menus-acao"];
    render(<DesignSystemView />);

    expect(screen.getByText("Menu Kebab (<ActionMenu />)")).toBeInTheDocument();
    expect(screen.getByText("Menu de Seta (<ChevronActionMenu />)")).toBeInTheDocument();
    expect(screen.getByText("Menu de Colunas (<ColumnSelector />)")).toBeInTheDocument();

    expect(screen.queryByText(/Regra Pétrea/i)).toBeNull();
    expect(screen.queryByText(/Clique no botão Kebab/i)).toBeNull();
    expect(screen.queryByText(/Observe que cada item/i)).toBeNull();

    expect(screen.getByText("SF-101")).toBeInTheDocument();
    expect(screen.getByText("SF-102")).toBeInTheDocument();
    expect(screen.getByText("SF-103")).toBeInTheDocument();
    const colTrigger = screen.getByRole("button", { name: "Selecionar colunas da grade" });
    fireEvent.click(colTrigger);
    const colDialog = screen.getByRole("dialog", { name: "Configuração de colunas da tabela" });
    fireEvent.click(within(colDialog).getByLabelText("Responsável"));
    expect(screen.queryByRole("columnheader", { name: "Responsável" })).toBeNull();
    fireEvent.click(within(colDialog).getByRole("button", { name: "Restaurar" }));
    expect(screen.getByRole("columnheader", { name: "Responsável" })).toBeInTheDocument();
    fireEvent.click(colTrigger);

    const kebabTrigger = screen.getByRole("button", { name: "Ações" });
    expect(kebabTrigger.className).toContain("h-7");
    expect(kebabTrigger.className).toContain("w-7");
    expect(kebabTrigger.className).not.toContain("h-8");
    fireEvent.click(kebabTrigger);
    expect(screen.getByRole("button", { name: "Visualizar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Editar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Anexos" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Excluir" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Visualizar" }));
    expect(screen.getAllByText("Visualizar").length).toBeGreaterThanOrEqual(1);

    const mediaChevron = screen.getByTestId("demo-chevron-media");
    expect(mediaChevron).toHaveAttribute("data-surface", "media");
    expect(screen.getByTestId("demo-chevron-default")).toBeInTheDocument();
    expect(screen.getByTestId("demo-chevron-inline")).toBeInTheDocument();

    fireEvent.click(mediaChevron);
    expect(screen.getByRole("button", { name: "Encaminhar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Arquivos" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Arquivos" }));
    expect(screen.getAllByText("Arquivos").length).toBeGreaterThanOrEqual(1);
  });

  it("remove avisos 'Regra Pétrea', etiquetas soltas e caixas DO/DON'T em /d/sf-design/cores-tokens e /d/sf-design/formularios-inputs", () => {
    mockSegments = ["d", "sf-design", "cores-tokens"];
    const { unmount } = render(<DesignSystemView />);

    expect(screen.getByText("Tokens Semânticos")).toBeInTheDocument();
    expect(screen.queryByText(/Regra Pétrea/i)).toBeNull();
    expect(screen.queryByText(/Uso Exclusivo sob Pedido Explícito/i)).toBeNull();
    unmount();

    mockSegments = ["d", "sf-design", "formularios-inputs"];
    render(<DesignSystemView />);

    expect(screen.queryByText(/Regra Pétrea/i)).toBeNull();
    expect(screen.queryByText(/Proibido/i)).toBeNull();
    expect(screen.queryByText(/Botão \(×\) automático/i)).toBeNull();
    expect(screen.queryByText(/border-destructive/i)).toBeNull();
    expect(screen.queryByText(/Padrão Canônico Obrigatório/i)).toBeNull();
  });

  it("mantém /d/sf-design/tabelas-grids focada em ListingFilters + DataTableCard com ColumnSelector (sem PeriodListingFilters)", () => {
    mockSegments = ["d", "sf-design", "tabelas-grids"];
    render(<DesignSystemView />);

    expect(screen.getByPlaceholderText("Filtrar...")).toBeInTheDocument();
    expect(screen.getByText("SF-2026-0104")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Selecionar colunas da grade" })
    ).toBeInTheDocument();
    expect(screen.queryByTestId("period-listing-filters")).toBeNull();
  });

  it("renderiza seção /d/sf-design/feed-chat com <ChatFeed />, <ChatComposer />, divisor diário e acessibilidade", () => {
    mockSegments = ["d", "sf-design", "feed-chat"];
    render(<DesignSystemView />);

    expect(screen.getByTestId("chat-feed-scroll-container")).toBeInTheDocument();
    expect(screen.getAllByTestId("chat-date-divider").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByTestId("drawer-accessibility-section")).toBeInTheDocument();
    expect(
      screen.getByText(/Exemplo de Uso — <ChatFeed \/> \+ <ChatComposer \/>/i)
    ).toBeInTheDocument();

    const input = screen.getByPlaceholderText(/Escreva uma mensagem de teste/i);
    fireEvent.change(input, { target: { value: "Mensagem nova na vitrine" } });
    fireEvent.click(screen.getByRole("button", { name: "Enviar" }));
    expect(screen.getByText("Mensagem nova na vitrine")).toBeInTheDocument();
  });

  it("exibe SWISS_DESIGN.md em /d/suico-design e permite alternar claro e escuro em tokens-tema, site-publico e painel-loja", () => {
    mockSegments = ["d", "suico-design"];
    const { unmount: unmountDoc } = render(<DesignSystemView />);
    expect(screen.getAllByText("SWISS_DESIGN.md").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/SoftForge 2ª Geração — Design Suíço/i)).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalled();
    unmountDoc();

    mockSegments = ["d", "suico-design", "tokens-tema"];
    const { unmount: unmountTokens } = render(<DesignSystemView />);
    const preview = screen.getByTestId("swiss-theme-preview");
    expect(preview).toHaveAttribute("data-theme-mode", "light");
    expect(screen.getByText("stone-50")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Modo Escuro/i }));
    expect(preview).toHaveAttribute("data-theme-mode", "dark");
    expect(screen.getByText("stone-950")).toBeInTheDocument();
    unmountTokens();

    mockSegments = ["d", "suico-design", "site-publico"];
    const { unmount: unmountSite } = render(<DesignSystemView />);
    expect(screen.getByTestId("swiss-public-site-preview")).toBeInTheDocument();
    expect(screen.getByText(/Honda Civic Touring 1.5/i)).toBeInTheDocument();
    unmountSite();

    mockSegments = ["d", "suico-design", "painel-loja"];
    render(<DesignSystemView />);
    expect(screen.getByTestId("swiss-store-panel-preview")).toBeInTheDocument();
    expect(screen.getByText(/Jeep Compass Longitude/i)).toBeInTheDocument();
  });
});
