import React, { useState } from "react";
import {
  IconAdjustmentsHorizontal,
  IconGridDots,
  IconLayout,
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconLayoutSidebarRight,
  IconMenu2,
} from "@tabler/icons-react";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { PageFullscreenMenu } from "@/components/ui/page-fullscreen-menu";
import { cn } from "@/lib/utils";

export const WireframeBlueprintSection: React.FC = () => {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [showTabBar, setShowTabBar] = useState(true);
  const [showSubSidebar, setShowSubSidebar] = useState(false);
  const [showPageContent, setShowPageContent] = useState(false);
  const [showSliceDrawer, setShowSliceDrawer] = useState(false);

  const sidebarWidthPx = sidebarCollapsed ? 56 : 240;
  const topBarHeightPx = showTabBar ? 86 : 48;
  const subSidebarWidthPx = showSubSidebar ? 224 : 0;
  const zone2WidthFormula = `calc(100vw - ${sidebarWidthPx}px)`;
  const zone4WidthFormula = showSubSidebar
    ? `calc(100vw - ${sidebarWidthPx}px - ${subSidebarWidthPx}px)`
    : `calc(100vw - ${sidebarWidthPx}px)`;

  return (
    <div className="space-y-5">
      <Card className="border-border shadow-2xs overflow-hidden">
        {/* CABEÇALHO: TÍTULO CURTO + KEBAB INTERNO DA PÁGINA | BARRA DE SIMULAÇÃO INTERATIVA */}
        <CardHeader className="space-y-4 border-b border-border bg-card pb-4">
          <div className="flex items-center justify-between gap-3">
            <CardTitle className="flex items-center gap-2 text-base font-bold tracking-tight text-foreground">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
                <IconLayout size={16} stroke={2} />
              </span>
              <span>Wireframe & Cotas do Esqueleto</span>
            </CardTitle>

            <PageFullscreenMenu enableFullscreen />
          </div>

          {/* Barra de Controles de Simulação */}
          <div className="rounded-lg border border-border bg-muted/30 p-2.5 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-2.5">
            {/* Controle Segmented da Sidebar Principal (Zona 1) */}
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground px-1">
                Zona 1 (Sidebar):
              </span>
              <div className="inline-flex items-center rounded-lg border border-border bg-background p-0.5 shadow-2xs">
                <button
                  type="button"
                  aria-pressed={!sidebarCollapsed}
                  onClick={() => setSidebarCollapsed(false)}
                  className={cn(
                    "inline-flex items-center gap-1.5 h-7 px-3 rounded-md text-xs font-medium transition-all",
                    !sidebarCollapsed
                      ? "bg-primary text-primary-foreground shadow-2xs"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  <IconLayoutSidebarLeftExpand size={14} />
                  <span>Expandida (240px)</span>
                </button>
                <button
                  type="button"
                  aria-pressed={sidebarCollapsed}
                  onClick={() => setSidebarCollapsed(true)}
                  className={cn(
                    "inline-flex items-center gap-1.5 h-7 px-3 rounded-md text-xs font-medium transition-all",
                    sidebarCollapsed
                      ? "bg-primary text-primary-foreground shadow-2xs"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  <IconLayoutSidebarLeftCollapse size={14} />
                  <span>Recolhida (56px)</span>
                </button>
              </div>
            </div>

            {/* Controles de Painéis Opcionais (Zona 2.2, Zona 3, Zona 4 Miolo e Zona 5) */}
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground px-1">
                Painéis Opcionais:
              </span>
              <button
                type="button"
                aria-pressed={showTabBar}
                onClick={() => setShowTabBar((v) => !v)}
                className={cn(
                  "inline-flex items-center gap-2 h-8 px-3 rounded-lg border text-xs font-medium transition-all",
                  showTabBar
                    ? "border-primary bg-primary/10 text-primary shadow-2xs"
                    : "border-border bg-background text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                )}
              >
                <span
                  className={cn(
                    "h-2 w-2 rounded-full",
                    showTabBar ? "bg-primary" : "bg-muted-foreground/40"
                  )}
                />
                <IconLayout size={14} />
                <span>Zona 2.2 • Barra de Abas (38px)</span>
              </button>

              <button
                type="button"
                aria-pressed={showSubSidebar}
                onClick={() => setShowSubSidebar((v) => !v)}
                className={cn(
                  "inline-flex items-center gap-2 h-8 px-3 rounded-lg border text-xs font-medium transition-all",
                  showSubSidebar
                    ? "border-primary bg-primary/10 text-primary shadow-2xs"
                    : "border-border bg-background text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                )}
              >
                <span
                  className={cn(
                    "h-2 w-2 rounded-full",
                    showSubSidebar ? "bg-primary" : "bg-muted-foreground/40"
                  )}
                />
                <IconAdjustmentsHorizontal size={14} />
                <span>Zona 3 • Sub-Sidebar (224px)</span>
              </button>

              <button
                type="button"
                aria-pressed={showPageContent}
                onClick={() => setShowPageContent((v) => !v)}
                className={cn(
                  "inline-flex items-center gap-2 h-8 px-3 rounded-lg border text-xs font-medium transition-all",
                  showPageContent
                    ? "border-primary bg-primary/10 text-primary shadow-2xs"
                    : "border-border bg-background text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                )}
              >
                <span
                  className={cn(
                    "h-2 w-2 rounded-full",
                    showPageContent ? "bg-primary" : "bg-muted-foreground/40"
                  )}
                />
                <IconGridDots size={14} />
                <span>Zona 4 • Miolo (4.1–4.4)</span>
              </button>

              <button
                type="button"
                aria-pressed={showSliceDrawer}
                onClick={() => setShowSliceDrawer((v) => !v)}
                className={cn(
                  "inline-flex items-center gap-2 h-8 px-3 rounded-lg border text-xs font-medium transition-all",
                  showSliceDrawer
                    ? "border-primary bg-primary/10 text-primary shadow-2xs"
                    : "border-border bg-background text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                )}
              >
                <span
                  className={cn(
                    "h-2 w-2 rounded-full",
                    showSliceDrawer ? "bg-primary" : "bg-muted-foreground/40"
                  )}
                />
                <IconLayoutSidebarRight size={14} />
                <span>Zona 5 • Drawer Auxiliar (512px)</span>
              </button>
            </div>
          </div>
        </CardHeader>

        <CardContent className="p-4 sm:p-5 space-y-6">
          {/* PLANTA ARQUITETÔNICA LIMPA DO ESQUELETO EXTERNO (100% SELECIONÁVEL) */}
          <div
            data-testid="wireframe-blueprint"
            className="overflow-x-auto rounded-xl border-2 border-foreground/80 bg-background shadow-xs select-text"
          >
            <div className="flex w-full min-w-[880px] min-h-[540px] font-mono text-xs select-text">
              {/* ZONA 1 • SIDEBAR PRINCIPAL */}
              <div
                data-testid="wireframe-zone-1"
                className={cn(
                  "border-r-2 border-foreground/80 bg-card/50 flex flex-col shrink-0 transition-all duration-200",
                  sidebarCollapsed ? "w-56" : "w-72"
                )}
              >
                <div className="h-11 border-b-2 border-foreground/80 px-3 flex flex-col justify-center bg-primary/10 shrink-0">
                  <div className="font-bold text-[11px] leading-tight text-primary">
                    ZONA 1 • Sidebar Principal
                  </div>
                  <div className="text-[10px] leading-tight text-foreground font-semibold">
                    {sidebarWidthPx}px × 100vh
                  </div>
                </div>

                {/* ZONA 1.1 • BRAND */}
                <div className="h-12 border-b border-dashed border-foreground/60 px-3 flex items-center justify-between gap-2 bg-background/60 shrink-0">
                  <span className="font-bold text-[11px] text-foreground">
                    ZONA 1.1 • Brand
                  </span>
                  <span className="text-[10px] font-semibold text-muted-foreground">
                    48px
                  </span>
                </div>

                {/* ZONA 1.2 • WORKSPACE */}
                {!sidebarCollapsed && (
                  <div className="h-[38px] border-b border-dashed border-foreground/60 px-3 flex items-center justify-between gap-2 bg-muted/25 shrink-0">
                    <span className="font-bold text-[11px] text-foreground">
                      ZONA 1.2 • Workspace
                    </span>
                    <span className="text-[10px] font-semibold text-muted-foreground">
                      38px
                    </span>
                  </div>
                )}

                {/* ZONA 1.3 • NAVEGAÇÃO */}
                <div className="flex-1 px-3 py-4 flex flex-col items-center justify-center text-center bg-card/30">
                  <span className="font-bold text-[11px] text-foreground">
                    ZONA 1.3 • Navegação
                  </span>
                  <span className="text-[10px] font-semibold text-muted-foreground mt-1">
                    flex-1
                  </span>
                </div>

                {/* ZONA 1.4 • RODAPÉ */}
                <div className="h-[45px] border-t border-dashed border-foreground/60 px-3 flex items-center justify-between gap-2 bg-muted/20 shrink-0">
                  <span className="font-bold text-[11px] text-foreground">
                    ZONA 1.4 • Rodapé
                  </span>
                  <span className="text-[10px] font-semibold text-muted-foreground">
                    ~45px
                  </span>
                </div>
              </div>

              {/* COLUNA DIREITA: ZONA 2 + [ZONA 3 | ZONA 4 | ZONA 5] */}
              <div className="flex-1 flex flex-col min-w-0">
                {/* ZONA 2 • BARRA SUPERIOR */}
                <div
                  data-testid="wireframe-zone-2"
                  className="w-full border-b-2 border-foreground/80 bg-card/50 shrink-0"
                >
                  <div className="h-11 border-b-2 border-foreground/80 px-4 flex items-center justify-between gap-2 bg-primary/10">
                    <span className="font-bold text-[11px] text-primary">
                      ZONA 2 • Barra Superior
                    </span>
                    <span className="text-[10px] font-semibold text-foreground">
                      {zone2WidthFormula} × {topBarHeightPx}px
                      {!showTabBar ? " (sem abas)" : ""}
                    </span>
                  </div>

                  {/* ZONA 2.1 • TOPBAR GLOBAL */}
                  <div
                    className={cn(
                      "h-12 px-4 flex items-center justify-between gap-2 bg-background/60",
                      showTabBar && "border-b border-dashed border-foreground/60"
                    )}
                  >
                    <span className="font-bold text-[11px] text-foreground">
                      ZONA 2.1 • Topbar Global
                    </span>
                    <span className="text-[10px] font-semibold text-muted-foreground">
                      48px
                    </span>
                  </div>

                  {/* ZONA 2.2 • BARRA DE ABAS */}
                  {showTabBar && (
                    <div className="h-[38px] pl-4 flex items-center justify-between gap-2 bg-muted/25">
                      <span className="font-bold text-[11px] text-foreground">
                        ZONA 2.2 • Barra de Abas
                      </span>
                      <div className="flex h-full items-center gap-2">
                        <span className="text-[10px] font-semibold text-muted-foreground">
                          38px • fixa
                        </span>
                        <span
                          aria-hidden="true"
                          className="inline-flex h-full w-9 items-center justify-center border-l border-dashed border-foreground/60 text-foreground"
                        >
                          <IconMenu2 size={13} stroke={1.8} />
                        </span>
                      </div>
                    </div>
                  )}
                </div>

                {/* ÁREA INFERIOR: ZONA 3 + ZONA 4 + ZONA 5 */}
                <div className="flex-1 flex min-w-0">
                  {/* ZONA 3 • SUB-SIDEBAR */}
                  {showSubSidebar && (
                    <div
                      data-testid="wireframe-zone-3"
                      className="w-52 border-r-2 border-foreground/80 bg-muted/20 flex flex-col shrink-0"
                    >
                      <div className="border-b-2 border-foreground/80 px-3 py-2 bg-primary/5">
                        <div className="font-bold text-[11px] text-primary">
                          ZONA 3 • Sub-Sidebar
                        </div>
                        <div className="text-[10px] font-semibold text-foreground">
                          224px × calc(100vh - {topBarHeightPx}px)
                        </div>
                      </div>

                      <div className="border-b border-dashed border-foreground/60 px-3 py-2.5 flex items-center justify-between gap-2 bg-background/60">
                        <span className="font-bold text-[11px] text-foreground">
                          ZONA 3.1 • Busca
                        </span>
                        <span className="text-[10px] font-semibold text-muted-foreground">
                          ~48px
                        </span>
                      </div>

                      <div className="flex-1 px-3 py-4 flex flex-col items-center justify-center text-center">
                        <span className="font-bold text-[11px] text-foreground">
                          ZONA 3.2 • Sub-rotas
                        </span>
                        <span className="text-[10px] font-semibold text-muted-foreground mt-1">
                          flex-1
                        </span>
                      </div>
                    </div>
                  )}

                  {/* ZONA 4 • ÁREA ÚTIL (<main>) */}
                  <div
                    data-testid="wireframe-zone-4"
                    className="flex-1 flex flex-col min-w-0 bg-background"
                  >
                    {!showPageContent ? (
                      <div className="flex-1 p-6 flex flex-col items-center justify-center text-center">
                        <span className="font-bold text-xs text-primary">
                          ZONA 4 • Área Útil (&lt;main&gt;)
                        </span>
                        <span className="text-[11px] font-semibold text-foreground mt-1">
                          {zone4WidthFormula} × flex-1
                        </span>
                      </div>
                    ) : (
                      <div className="flex-1 p-4 flex flex-col gap-3 min-w-0">
                        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-dashed border-foreground/60 pb-2">
                          <span className="font-bold text-[11px] text-primary">
                            ZONA 4 • Área Útil (&lt;main&gt;)
                          </span>
                          <span className="text-[10px] font-semibold text-foreground">
                            {zone4WidthFormula} × flex-1
                          </span>
                        </div>

                        <div className="border border-dashed border-foreground/60 rounded-md px-3 py-2 flex items-center justify-between gap-2 bg-primary/5">
                          <span className="font-bold text-[11px] text-foreground">
                            ZONA 4.1 • Topo (&lt;PageHeader /&gt;)
                          </span>
                          <span className="text-[10px] font-semibold text-muted-foreground">
                            32px
                          </span>
                        </div>

                        <div className="border border-dashed border-foreground/60 rounded-md px-3 py-2.5 flex items-center justify-between gap-2 bg-card/60">
                          <span className="font-bold text-[11px] text-foreground">
                            ZONA 4.2 • Indicadores (&lt;KpiGrid /&gt;)
                          </span>
                          <span className="text-[10px] font-semibold text-muted-foreground">
                            ~68px
                          </span>
                        </div>

                        <div className="border border-dashed border-foreground/60 rounded-md px-3 py-2 flex items-center justify-between gap-2 bg-card/60">
                          <span className="font-bold text-[11px] text-foreground">
                            ZONA 4.3 • Filtros (&lt;ListingFilters /&gt;)
                          </span>
                          <span className="text-[10px] font-semibold text-muted-foreground">
                            ~48px
                          </span>
                        </div>

                        <div className="flex-1 min-h-[120px] border border-dashed border-foreground/60 rounded-md px-3 py-3 flex items-center justify-between gap-2 bg-card/60">
                          <span className="font-bold text-[11px] text-foreground">
                            ZONA 4.4 • Tabela (&lt;DataTableCard /&gt;)
                          </span>
                          <span className="text-[10px] font-semibold text-muted-foreground">
                            Fluida
                          </span>
                        </div>
                      </div>
                    )}
                  </div>

                  {/* ZONA 5 • DRAWER AUXILIAR */}
                  {showSliceDrawer && (
                    <div
                      data-testid="wireframe-zone-5"
                      className="w-60 border-l-2 border-primary bg-card flex flex-col shrink-0"
                    >
                      <div className="border-b-2 border-primary/70 px-3 py-2 bg-primary/10">
                        <div className="font-bold text-[11px] text-primary">
                          ZONA 5 • Drawer Auxiliar
                        </div>
                        <div className="text-[10px] font-semibold text-foreground">
                          512px × 100vh
                        </div>
                      </div>

                      <div className="p-3 flex-1 flex flex-col gap-2.5">
                        <div className="border border-dashed border-primary/50 rounded-md p-2.5 bg-primary/5 flex items-center justify-between gap-2">
                          <span className="font-bold text-[11px] text-foreground">
                            ZONA 5.1 • Cadastros Auxiliares
                          </span>
                          <span className="text-[10px] font-semibold text-muted-foreground shrink-0">
                            100% do Drawer
                          </span>
                        </div>

                        <div className="border border-dashed border-border rounded-md p-2.5 flex items-center justify-between gap-2">
                          <span className="font-bold text-[11px] text-foreground">
                            ZONA 5.2 • Links & Módulos
                          </span>
                          <span className="text-[10px] font-semibold text-muted-foreground shrink-0">
                            100% do Drawer
                          </span>
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>

          {/* TABELA DE ESPECIFICAÇÕES TÉCNICAS DE MEDIDAS, MARGENS E PADDINGS POR ZONA */}
          <div
            data-testid="wireframe-spec-table"
            className="overflow-x-auto rounded-lg border border-border bg-card select-text"
          >
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="py-2.5 px-3 w-28">Zona</th>
                  <th className="py-2.5 px-3">Componente / Área do Esqueleto</th>
                  <th className="py-2.5 px-3 w-40">Altura (H)</th>
                  <th className="py-2.5 px-3 w-48">Largura (W)</th>
                  <th className="py-2.5 px-3">Margens, Paddings e Gaps</th>
                  <th className="py-2.5 px-3">Classes Tailwind Oficiais</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 1</td>
                  <td className="py-2 px-3 font-semibold">Sidebar Principal (&lt;aside&gt;)</td>
                  <td className="py-2 px-3 font-mono">100vh (h-screen)</td>
                  <td className="py-2 px-3 font-mono">240px (w-60) / 56px (w-14)</td>
                  <td className="py-2 px-3 font-mono">top-0 • Borda direita 1px</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    sticky top-0 h-screen w-60 / w-14 border-r bg-card z-20
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 1.1</td>
                  <td className="py-2 px-3 font-semibold">
                    Brand Header (Apenas Ícone + Nome do Módulo, sem subtítulo)
                  </td>
                  <td className="py-2 px-3 font-mono">48px (h-12)</td>
                  <td className="py-2 px-3 font-mono">100% da Sidebar</td>
                  <td className="py-2 px-3 font-mono">Padding H: 14px (px-3.5) • Gap: 10px (gap-2.5)</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    h-12 border-b border-border px-3.5 flex items-center
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 1.2</td>
                  <td className="py-2 px-3 font-semibold">Seletor de Workspace (Alinhado à ZONA 2.2)</td>
                  <td className="py-2 px-3 font-mono">38px (h-[38px])</td>
                  <td className="py-2 px-3 font-mono">100% da Sidebar</td>
                  <td className="py-2 px-3 font-mono">Padding H: 10px (px-2.5) • Select: 28px (h-7)</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    h-[38px] px-2.5 flex items-center border-b border-border bg-muted/30
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 1.3</td>
                  <td className="py-2 px-3 font-semibold">Navegação de Slices (&lt;nav&gt;)</td>
                  <td className="py-2 px-3 font-mono">flex-1</td>
                  <td className="py-2 px-3 font-mono">100% da Sidebar</td>
                  <td className="py-2 px-3 font-mono">Nav: px-2 py-2 space-y-3.5 • Seção: 10px • Item: px-2.5 py-1.5 (14px)</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    px-2 py-2 space-y-3.5 text-sm (recolhida: lista contínua px-2 py-1.5 space-y-0.5)
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 1.4</td>
                  <td className="py-2 px-3 font-semibold">Rodapé de Perfil & Sessão</td>
                  <td className="py-2 px-3 font-mono">~45px</td>
                  <td className="py-2 px-3 font-mono">100% da Sidebar</td>
                  <td className="py-2 px-3 font-mono">Padding: 10px × 8px (px-2.5 py-2) • Avatar: 28×28</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    border-t border-border bg-muted/20 px-2.5 py-2
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 2</td>
                  <td className="py-2 px-3 font-semibold">Barra Superior (Topbar Global + Barra de Abas)</td>
                  <td className="py-2 px-3 font-mono">86px (fixa: 48px + 38px)</td>
                  <td className="py-2 px-3 font-mono">calc(100vw - ZONA 1)</td>
                  <td className="py-2 px-3 font-mono">Container superior fixo (--sf-shell-top-offset: 86px)</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    sticky top-0 z-40 w-full
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 2.1</td>
                  <td className="py-2 px-3 font-semibold">Topbar Global (&lt;header&gt;)</td>
                  <td className="py-2 px-3 font-mono">48px (h-12)</td>
                  <td className="py-2 px-3 font-mono">calc(100vw - ZONA 1)</td>
                  <td className="py-2 px-3 font-mono">Padding H: 24px (px-6) • Botões: 32×32px (h-8 w-8)</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    h-12 sticky top-0 z-40 border-b bg-card/95 px-6
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 2.2</td>
                  <td className="py-2 px-3 font-semibold">
                    Barra de Abas (1ª aba [🏠 Home] + Abas da Sessão + Menu Hambúrguer Canônico)
                  </td>
                  <td className="py-2 px-3 font-mono">38px (h-[38px]) fixa</td>
                  <td className="py-2 px-3 font-mono">calc(100vw - ZONA 1)</td>
                  <td className="py-2 px-3 font-mono">
                    Abas flex-1 (px-2, h-full) • Menu hambúrguer fixo à direita (w-10 h-full border-l)
                  </td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    h-[38px] sticky top-12 z-20 border-b bg-background flex items-stretch
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 3</td>
                  <td className="py-2 px-3 font-semibold">Sub-Sidebar (&lt;SecondarySidebar /&gt;)</td>
                  <td className="py-2 px-3 font-mono">calc(100vh - 86px)</td>
                  <td className="py-2 px-3 font-mono">224px (w-56) ou 0px</td>
                  <td className="py-2 px-3 font-mono">Busca: p-2.5 (10px) • Nav: px-2 py-2.5 space-y-5 (pl-4)</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    w-56 sticky top-[86px] h-[calc(100vh-86px)] border-r
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 4</td>
                  <td className="py-2 px-3 font-semibold">Área Útil Principal (&lt;main&gt;)</td>
                  <td className="py-2 px-3 font-mono">flex-1 / 100vh (Tela Cheia)</td>
                  <td className="py-2 px-3 font-mono">calc(100vw - Z1 - Z3) / 100vw</td>
                  <td className="py-2 px-3 font-mono">Padding: px-6 pt-4 pb-6 • w-full max-w-none (100% horizontal)</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    relative flex-1 / fixed inset-0 m-0 z-[45] h-screen w-screen
                  </td>
                </tr>
                {showPageContent && (
                  <>
                    <tr className="hover:bg-muted/30">
                      <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 4.1</td>
                      <td className="py-2 px-3 font-semibold">
                        Topo de Ações (&lt;PageHeader /&gt; | &lt;ListingHeader /&gt;)
                      </td>
                      <td className="py-2 px-3 font-mono">32px (h-8) ou 0px (sem ações)</td>
                      <td className="py-2 px-3 font-mono">100% do container</td>
                      <td className="py-2 px-3 font-mono">Sem engrenagem • Apenas actions à direita (justify-end gap-2)</td>
                      <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                        !mt-0 flex flex-wrap items-center justify-end gap-2 -mb-2
                      </td>
                    </tr>
                    <tr className="hover:bg-muted/30">
                      <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 4.2</td>
                      <td className="py-2 px-3 font-semibold">Indicadores (&lt;KpiGrid /&gt; / &lt;KpiCard /&gt;)</td>
                      <td className="py-2 px-3 font-mono">~68px</td>
                      <td className="py-2 px-3 font-mono">100% (2 a 5 colunas)</td>
                      <td className="py-2 px-3 font-mono">Gap: 12px (gap-3) • Card: px-4 py-3 (16×12px)</td>
                      <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                        grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3
                      </td>
                    </tr>
                    <tr className="hover:bg-muted/30">
                      <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 4.3</td>
                      <td className="py-2 px-3 font-semibold">Barra de Filtros (&lt;ListingFilters /&gt;)</td>
                      <td className="py-2 px-3 font-mono">~48px</td>
                      <td className="py-2 px-3 font-mono">100% do container</td>
                      <td className="py-2 px-3 font-mono">Padding: 14px × 8px (px-3.5 py-2) • Busca: h-8 w-64</td>
                      <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                        rounded-lg border border-border bg-card px-3.5 py-2
                      </td>
                    </tr>
                    <tr className="hover:bg-muted/30">
                      <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 4.4</td>
                      <td className="py-2 px-3 font-semibold">Tabela (&lt;DataTableCard /&gt;) + Paginação</td>
                      <td className="py-2 px-3 font-mono">Fluida</td>
                      <td className="py-2 px-3 font-mono">100% do container</td>
                      <td className="py-2 px-3 font-mono">1ª Col Ações: 48px (w-12) • Paginação fora: space-y-2.5</td>
                      <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                        overflow-x-auto rounded-lg border border-border bg-card
                      </td>
                    </tr>
                  </>
                )}
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 5</td>
                  <td className="py-2 px-3 font-semibold">Drawer Auxiliar (&lt;SliceSettingsDrawer /&gt;)</td>
                  <td className="py-2 px-3 font-mono">100vh (inset-y-0)</td>
                  <td className="py-2 px-3 font-mono">512px (max-w-lg)</td>
                  <td className="py-2 px-3 font-mono">Header: px-5 py-4 • Body: p-5 space-y-6 • Footer: p-4</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    fixed inset-y-0 right-0 z-50 w-full max-w-lg border-l bg-card
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>
    </div>
  );
};
