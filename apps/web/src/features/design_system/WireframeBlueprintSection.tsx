import React, { useState } from "react";
import {
  IconAdjustmentsHorizontal,
  IconExternalLink,
  IconLayout,
  IconLayoutSidebarLeftCollapse,
  IconLayoutSidebarLeftExpand,
  IconLayoutSidebarRight,
  IconSettings,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

export interface WireframeBlueprintSectionProps {
  showOpenDedicatedButton?: boolean;
  onOpenDedicated?: () => void;
}

export const WireframeBlueprintSection: React.FC<WireframeBlueprintSectionProps> = ({
  showOpenDedicatedButton = false,
  onOpenDedicated,
}) => {
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [showSubSidebar, setShowSubSidebar] = useState(false);
  const [showSliceDrawer, setShowSliceDrawer] = useState(false);

  const sidebarWidthPx = sidebarCollapsed ? 56 : 240;
  const subSidebarWidthPx = showSubSidebar ? 224 : 0;

  return (
    <div className="space-y-5">
      <Card className="border-border shadow-2xs">
        <CardHeader className="flex flex-col xl:flex-row xl:items-center xl:justify-between gap-3 border-b border-border pb-3.5">
          <div className="space-y-1">
            <CardTitle className="flex items-center gap-2 text-sm sm:text-base font-bold text-foreground">
              <IconLayout size={18} className="text-primary shrink-0" />
              <span>
                Wireframe Estrutural & Cotas do Esqueleto de Layout (Blueprint)
              </span>
            </CardTitle>
            <CardDescription className="text-xs">
              Planta baixa em linhas demarcadoras com todas as zonas, larguras, alturas, margens e paddings do shell (Sidebar Principal, Topbar, Sub-Sidebar Contextual, Área Útil com PageHeader/KPIs/Filtros/DataTableCard e Drawer Auxiliar).
            </CardDescription>
          </div>

          <div className="flex items-center flex-wrap gap-1.5 shrink-0">
            <Button
              type="button"
              variant={!sidebarCollapsed ? "default" : "outline"}
              size="sm"
              onClick={() => setSidebarCollapsed(false)}
              className="h-8 text-xs gap-1.5"
            >
              <IconLayoutSidebarLeftExpand size={14} />
              <span>Sidebar Expandida (240px)</span>
            </Button>
            <Button
              type="button"
              variant={sidebarCollapsed ? "default" : "outline"}
              size="sm"
              onClick={() => setSidebarCollapsed(true)}
              className="h-8 text-xs gap-1.5"
            >
              <IconLayoutSidebarLeftCollapse size={14} />
              <span>Sidebar Recolhida (56px)</span>
            </Button>
            <Button
              type="button"
              variant={showSubSidebar ? "default" : "outline"}
              size="sm"
              onClick={() => setShowSubSidebar((v) => !v)}
              className="h-8 text-xs gap-1.5"
            >
              <IconAdjustmentsHorizontal size={14} />
              <span>
                {showSubSidebar ? "Com Sub-Sidebar (224px)" : "Sem Sub-Sidebar (0px)"}
              </span>
            </Button>
            <Button
              type="button"
              variant={showSliceDrawer ? "default" : "outline"}
              size="sm"
              onClick={() => setShowSliceDrawer((v) => !v)}
              className="h-8 text-xs gap-1.5"
            >
              <IconLayoutSidebarRight size={14} />
              <span>
                {showSliceDrawer ? "Drawer Aberto (512px)" : "Simular Drawer (512px)"}
              </span>
            </Button>
            {showOpenDedicatedButton && onOpenDedicated && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={onOpenDedicated}
                className="h-8 text-xs gap-1 text-primary"
              >
                <span>Ver em /design-system/wireframe</span>
                <IconExternalLink size={13} />
              </Button>
            )}
          </div>
        </CardHeader>

        <CardContent className="p-4 sm:p-5 space-y-5">
          {/* PLANTA BAIXA EM LINHAS DEMARCADORAS (BLUEPRINT) */}
          <div className="relative rounded-lg border-2 border-foreground/80 bg-background font-mono text-xs overflow-hidden select-none">
            <div className="flex w-full min-h-[580px]">
              {/* =================================================================
                  ZONA 1: SIDEBAR PRINCIPAL (sticky top-0 h-screen • w-60 / w-14)
                 ================================================================= */}
              <div
                className={`border-r-2 border-foreground/80 bg-card/60 flex flex-col justify-between transition-all duration-200 shrink-0 ${
                  sidebarCollapsed ? "w-20 sm:w-24" : "w-56 sm:w-64"
                }`}
              >
                <div className="flex flex-col">
                  {/* ZONA 1.1: BRAND HEADER DO APP ATIVO (56px / h-14) */}
                  <div className="h-14 border-b-2 border-dashed border-foreground/70 px-2.5 flex flex-col justify-center bg-primary/5">
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-bold text-[10px] text-primary truncate">
                        ZONA 1.1 • BRAND HEADER
                      </span>
                      <span className="text-[10px] font-bold text-foreground shrink-0">
                        H: 56px
                      </span>
                    </div>
                    {!sidebarCollapsed ? (
                      <div className="text-[9px] text-muted-foreground truncate mt-0.5">
                        h-14 • px-3.5 • [Ícone 28x28] + Nome do Módulo (sem subtítulo)
                      </div>
                    ) : (
                      <div className="text-[9px] text-muted-foreground truncate mt-0.5">
                        px-1 • [⚡]
                      </div>
                    )}
                  </div>

                  {/* ZONA 1.2: SELETOR DE WORKSPACE (Apenas quando expandida) */}
                  {!sidebarCollapsed && (
                    <div className="border-b border-dashed border-border px-2.5 py-2 bg-muted/30">
                      <div className="flex items-center justify-between text-[10px]">
                        <span className="font-bold text-foreground">
                          ZONA 1.2 • WORKSPACE
                        </span>
                        <span className="text-muted-foreground">~44px</span>
                      </div>
                      <div className="mt-1 h-6 border border-dashed border-border rounded px-1.5 flex items-center justify-between text-[9px] text-muted-foreground bg-background">
                        <span>Select h-7 (28px)</span>
                        <span>[+ 28x28]</span>
                      </div>
                      <div className="text-[9px] text-muted-foreground mt-0.5">
                        px-2.5 (10px) • py-2 (8px)
                      </div>
                    </div>
                  )}

                  {/* ZONA 1.3: NAVEGAÇÃO DE SLICES DO APP ATIVO (<nav>) */}
                  <div className="p-2.5 space-y-2">
                    <div className="border border-dashed border-border p-2 space-y-1.5">
                      <div className="font-bold text-[10px] text-foreground">
                        ZONA 1 • SIDEBAR (&lt;aside&gt;)
                      </div>
                      <div className="text-[10px] text-muted-foreground">
                        W:{" "}
                        <strong className="text-foreground">
                          {sidebarCollapsed ? "56px (w-14)" : "240px (w-60)"}
                        </strong>
                      </div>
                      <div className="text-[10px] text-muted-foreground">
                        H: <strong className="text-foreground">100vh (h-screen)</strong>
                      </div>
                      {!sidebarCollapsed ? (
                        <div className="pt-1 space-y-1 text-[9px] text-muted-foreground">
                          <div className="border border-dashed border-border px-1.5 py-1">
                            ZONA 1.3 • &lt;nav&gt;: px-2 (8px) py-1.5 (6px)
                          </div>
                          <div className="border border-dashed border-primary/50 bg-primary/5 text-primary px-1.5 py-1 font-semibold">
                            Item Ativo: px-2.5 py-1.5 • 14px • Ícone 18px
                          </div>
                          <div className="border border-dashed border-border px-1.5 py-1">
                            Item Inativo: px-2.5 py-1.5 • gap-2.5 (10px)
                          </div>
                        </div>
                      ) : (
                        <div className="pt-1 space-y-1 text-[9px] text-muted-foreground text-center">
                          <div className="border border-dashed border-primary/50 bg-primary/5 text-primary py-1">
                            [32x32]
                          </div>
                          <div className="border border-dashed border-border py-1">
                            [32x32]
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                </div>

                {/* ZONA 1.4: RODAPÉ DE PERFIL & SESSÃO */}
                <div className="border-t-2 border-dashed border-foreground/70 px-2.5 py-2 bg-muted/20">
                  <div className="flex items-center justify-between text-[10px]">
                    <span className="font-bold text-foreground truncate">
                      ZONA 1.4 • RODAPÉ
                    </span>
                    <span className="text-[9px] text-muted-foreground">~45px</span>
                  </div>
                  <div className="text-[9px] text-muted-foreground truncate mt-0.5">
                    {sidebarCollapsed
                      ? "px-1 py-2 • [Avatar 28] [⋮ 32]"
                      : "px-2.5 py-2 • Avatar 28x28 + ActionMenu 32x32"}
                  </div>
                </div>
              </div>

              {/* =================================================================
                  COLUNA À DIREITA DA SIDEBAR (ZONA 2 TOPBAR + [ZONA 3 | ZONA 4])
                 ================================================================= */}
              <div className="flex-1 flex flex-col min-w-0">
                {/* ZONA 2: TOPBAR GLOBAL (<header> • h-14 / 56px) */}
                <div className="h-14 w-full border-b-2 border-foreground/80 px-4 flex items-center justify-between gap-2 bg-card/80">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="inline-flex items-center px-1.5 py-0.5 rounded border border-primary bg-primary/10 font-bold text-[10px] text-primary shrink-0">
                      ZONA 2 • TOPBAR (&lt;header&gt;)
                    </span>
                    <span className="text-[10px] text-muted-foreground truncate">
                      sticky top-0 • H: <strong className="text-foreground">56px (h-14)</strong> • Padding H:{" "}
                      <strong className="text-foreground">24px (px-6)</strong> • [&lt; 32x32] |{" "}
                      {sidebarCollapsed ? "Workspace > " : ""}App &gt; Slice
                      {showSubSidebar ? " > Sub-rota" : ""}
                    </span>
                  </div>
                  <div className="hidden lg:flex items-center gap-1.5 shrink-0 text-[9px] text-muted-foreground">
                    <span className="border border-dashed border-border px-1.5 py-0.5">
                      [⠿ Apps Ctrl+K]
                    </span>
                    <span className="border border-dashed border-border px-1.5 py-0.5">
                      [☀/🌙 32x32]
                    </span>
                    <span className="border border-dashed border-border px-1.5 py-0.5">
                      [Idioma]
                    </span>
                    <span className="border border-dashed border-border px-1.5 py-0.5">
                      [🔔 32x32]
                    </span>
                  </div>
                </div>

                {/* ÁREA ABAIXO DA TOPBAR: [ZONA 3 SUB-SIDEBAR CONTEXTUAL | ZONA 4 MAIN] */}
                <div className="flex-1 flex min-w-0 relative">
                  {/* ZONA 3: SUB-SIDEBAR CONTEXTUAL (<SecondarySidebar /> • w-56 / 224px) */}
                  {showSubSidebar && (
                    <div className="w-48 sm:w-56 border-r-2 border-foreground/80 bg-muted/20 flex flex-col justify-between shrink-0">
                      <div>
                        {/* ZONA 3.1: BUSCA DA SUB-SIDEBAR */}
                        <div className="p-2.5 border-b border-dashed border-foreground/60 bg-card/40">
                          <div className="flex items-center justify-between text-[10px]">
                            <span className="font-bold text-primary">
                              ZONA 3.1 • BUSCA
                            </span>
                            <span className="text-muted-foreground">p-2.5 (10px)</span>
                          </div>
                          <div className="mt-1 h-6 border border-dashed border-border rounded px-1.5 flex items-center justify-between text-[9px] text-muted-foreground bg-background">
                            <span>🔍 Filtrar... (h-7 / 28px)</span>
                            <span>[×]</span>
                          </div>
                        </div>

                        {/* ZONA 3.2: GRUPOS E SUB-ROTAS */}
                        <div className="p-2 space-y-2">
                          <div className="border border-dashed border-border p-2 space-y-1.5">
                            <div className="font-bold text-[10px] text-foreground">
                              ZONA 3 • SUB-SIDEBAR
                            </div>
                            <div className="text-[10px] text-muted-foreground">
                              W: <strong className="text-foreground">224px (w-56)</strong>
                            </div>
                            <div className="text-[10px] text-muted-foreground">
                              H: <strong className="text-foreground">calc(100vh - 56px)</strong>
                            </div>
                            <div className="pt-1 space-y-1 text-[9px] text-muted-foreground">
                              <div className="text-[9px] font-bold uppercase tracking-wider text-muted-foreground">
                                1. GRUPO (10px uppercase)
                              </div>
                              <div className="border border-dashed border-primary/50 bg-primary/5 text-primary px-1.5 py-1 font-semibold">
                                • Sub-rota Ativa (13px • Ícone 15px)
                              </div>
                              <div className="border border-dashed border-border px-1.5 py-1">
                                • Sub-rota Inativa (px-2 py-1.5)
                              </div>
                            </div>
                          </div>
                        </div>
                      </div>

                      <div className="p-2 border-t border-dashed border-border text-[9px] text-muted-foreground text-center">
                        Cota Horizontal: ← 224px (w-56) →
                      </div>
                    </div>
                  )}

                  {/* ZONA 4: ÁREA ÚTIL PRINCIPAL (<main className="flex-1 p-6">) */}
                  <div className="flex-1 flex flex-col justify-between min-w-0 bg-background">
                    {/* Guia de Padding Superior de <main>: 24px (p-6) */}
                    <div className="h-6 border-b border-dashed border-border flex items-center justify-center text-[10px] text-muted-foreground bg-muted/15">
                      ↕ Padding Superior de &lt;main&gt;: 24px (p-6)
                    </div>

                    {/* Corpo Central com Guias de Margem Esquerda (24px) e Direita (24px) */}
                    <div className="flex-1 flex items-stretch min-w-0">
                      {/* Guia de Padding Esquerdo de <main>: 24px (p-6) */}
                      <div className="w-6 border-r border-dashed border-border flex items-center justify-center text-[9px] text-muted-foreground bg-muted/15 [writing-mode:vertical-lr] rotate-180 shrink-0">
                        Padding Esq: 24px (p-6)
                      </div>

                      {/* CONTAINER INTERNO (max-w-6xl mx-auto space-y-6) */}
                      <div className="flex-1 p-3 flex flex-col justify-between gap-2.5 min-w-0">
                        <div className="flex items-center justify-between text-[10px] text-muted-foreground border border-dashed border-border rounded px-2.5 py-1 bg-muted/20">
                          <span>
                            <strong className="text-foreground">ZONA 4 • CONTAINER (&lt;main&gt;)</strong>{" "}
                            • <code>max-w-6xl mx-auto space-y-6 (24px entre seções)</code>
                          </span>
                          <span>
                            Largura Fluida ={" "}
                            <code className="font-bold text-foreground">
                              100vw - {sidebarWidthPx}px
                              {showSubSidebar ? ` - ${subSidebarWidthPx}px` : ""} - 48px (2×24px)
                            </code>
                          </span>
                        </div>

                        {/* ZONA 4.1: PAGE HEADER / LISTING HEADER (border-b pb-4 • Sem Card!) */}
                        <div className="border-b-2 border-foreground/80 pb-2.5 pt-1 px-2 flex flex-col sm:flex-row sm:items-center justify-between gap-2 bg-primary/5">
                          <div className="min-w-0">
                            <div className="flex items-center gap-2">
                              <span className="inline-flex items-center px-1.5 py-0.5 rounded border border-primary text-[10px] font-bold text-primary">
                                ZONA 4.1 • &lt;PageHeader /&gt; | &lt;ListingHeader /&gt;
                              </span>
                              <span className="text-[10px] font-bold text-foreground truncate">
                                h1 (20px/24px) • Sem Card • border-b pb-4 (16px)
                              </span>
                            </div>
                            <div className="text-[9px] text-muted-foreground truncate mt-0.5">
                              subtitle em 1 linha (text-xs/sm • truncate • máx. ~60 caracteres)
                            </div>
                          </div>
                          <div className="flex items-center gap-1 shrink-0 text-[9px]">
                            <span className="h-6 px-2 border border-dashed border-border bg-background flex items-center">
                              [↻ Atualizar h-8]
                            </span>
                            <span className="h-6 px-2 border border-primary bg-primary text-primary-foreground font-semibold flex items-center">
                              [+ Ação Primária h-8 (32px)]
                            </span>
                            <button
                              type="button"
                              onClick={() => setShowSliceDrawer((v) => !v)}
                              title="Clique para simular abertura do Drawer Auxiliar (Zona 5)"
                              className="h-6 px-1.5 border border-primary text-primary bg-background hover:bg-primary/10 flex items-center gap-1 font-bold"
                            >
                              <IconSettings size={11} />
                              <span>[32x32]</span>
                            </button>
                          </div>
                        </div>

                        {/* ZONA 4.2: KPI GRID (<KpiGrid /> / <KpiCard />) */}
                        <div className="border border-dashed border-foreground/60 rounded p-2 bg-card/50">
                          <div className="flex items-center justify-between text-[10px] mb-1.5">
                            <span className="font-bold text-foreground">
                              ZONA 4.2 • BARRA DE INDICADORES (&lt;KpiGrid /&gt; / &lt;KpiCard /&gt;)
                            </span>
                            <span className="text-muted-foreground">
                              Gap: 12px (gap-3) • Card: px-4 py-3 (16px × 12px) • Ícone: 36x36px (h-9 w-9)
                            </span>
                          </div>
                          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[9px]">
                            {["KPI 1 (Default)", "KPI 2 (Info)", "KPI 3 (Warning)", "KPI 4 (Success)"].map(
                              (kpi) => (
                                <div
                                  key={kpi}
                                  className="border border-border rounded px-2 py-1.5 bg-card flex items-center justify-between"
                                >
                                  <span>{kpi}</span>
                                  <span className="text-muted-foreground">[36x36]</span>
                                </div>
                              )
                            )}
                          </div>
                        </div>

                        {/* ZONA 4.3: BARRA DE FILTROS (<ListingFilters />) */}
                        <div className="border border-foreground/70 rounded px-2.5 py-2 bg-card flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5">
                            <span className="font-bold text-[10px] text-foreground">
                              ZONA 4.3 • &lt;ListingFilters /&gt;
                            </span>
                            <span className="text-[9px] text-muted-foreground">
                              px-3.5 (14px) py-2 (8px) • Abas (p-1)
                            </span>
                          </div>
                          <div className="flex items-center gap-1 text-[9px] text-muted-foreground">
                            <span className="border border-dashed border-border px-2 py-0.5 bg-background">
                              [🔍 ClearableInput h-8 w-64 (256px) ×]
                            </span>
                            <span className="border border-dashed border-border px-2 py-0.5 bg-background">
                              [SearchableSelect 🔍]
                            </span>
                          </div>
                        </div>

                        {/* ZONA 4.4: TABELA CANÔNICA (<DataTableCard />) + PAGINAÇÃO EXTERNA */}
                        <div className="space-y-1.5">
                          <div className="border-2 border-foreground/80 rounded bg-card p-2.5 space-y-2">
                            <div className="flex items-center justify-between border-b border-dashed border-border pb-1.5">
                              <span className="font-bold text-[10px] text-foreground">
                                ZONA 4.4 • MOLDURA DA TABELA (&lt;DataTableCard /&gt;)
                              </span>
                              <span className="text-[9px] text-muted-foreground">
                                1ª Coluna Fixa: Ações [⋮ 32x32 em Portal fixed] • W: 48px (w-12)
                              </span>
                            </div>

                            <div className="grid grid-cols-12 border border-dashed border-border text-[9px]">
                              <div className="col-span-2 sm:col-span-1 border-r border-dashed border-border p-1.5 text-center font-bold bg-muted/40">
                                Ações (w-12)
                              </div>
                              <div className="col-span-3 sm:col-span-2 border-r border-dashed border-border p-1.5 font-bold bg-muted/40">
                                Código (font-mono)
                              </div>
                              <div className="col-span-4 sm:col-span-6 border-r border-dashed border-border p-1.5 font-bold bg-muted/40">
                                Descrição Principal (py-2 px-3)
                              </div>
                              <div className="col-span-3 sm:col-span-3 p-1.5 text-right font-bold bg-muted/40">
                                Valor / Saldo (text-right)
                              </div>
                            </div>

                            <div className="text-[9px] text-muted-foreground flex items-center justify-between pt-0.5">
                              <span>
                                Cabeçalho &lt;th&gt;: 11px uppercase py-2.5 px-3 • Células &lt;td&gt;: 12px py-2 px-3
                              </span>
                              <span>Moldura fecha exatamente na última linha de dados</span>
                            </div>
                          </div>

                          {/* Rodapé de Paginação Fora da Moldura */}
                          <div className="border border-dashed border-primary/60 rounded px-2.5 py-1 bg-primary/5 flex items-center justify-between text-[9px]">
                            <span className="font-semibold text-primary">
                              RODAPÉ DE PAGINAÇÃO EXTERNO (Fora da moldura • space-y-2.5 / 10px)
                            </span>
                            <span className="text-muted-foreground">
                              Exibindo 1 a 10 de N • [&lt; Anterior h-7] [Pág. 1/N] [Próxima &gt; h-7]
                            </span>
                          </div>
                        </div>
                      </div>

                      {/* Guia de Padding Direito de <main>: 24px (p-6) */}
                      <div className="w-6 border-l border-dashed border-border flex items-center justify-center text-[9px] text-muted-foreground bg-muted/15 [writing-mode:vertical-lr] shrink-0">
                        Padding Dir: 24px (p-6)
                      </div>
                    </div>

                    {/* Guia de Padding Inferior de <main>: 24px (p-6) */}
                    <div className="h-6 border-t border-dashed border-border flex items-center justify-center text-[10px] text-muted-foreground bg-muted/15">
                      ↕ Padding Inferior de &lt;main&gt;: 24px (p-6)
                    </div>
                  </div>

                  {/* ZONA 5: MENU DRAWER DO SLICE (<SliceSettingsDrawer /> • max-w-lg / 512px) */}
                  {showSliceDrawer && (
                    <div className="w-64 sm:w-80 border-l-2 border-primary bg-card shadow-2xl flex flex-col justify-between shrink-0 z-10">
                      <div className="p-3 border-b border-dashed border-primary/50 bg-primary/10 flex items-center justify-between">
                        <div>
                          <div className="font-bold text-[10px] text-primary">
                            ZONA 5 • &lt;SliceSettingsDrawer /&gt;
                          </div>
                          <div className="text-[9px] text-muted-foreground">
                            fixed inset-y-0 right-0 • W: <strong>512px (max-w-lg)</strong>
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => setShowSliceDrawer(false)}
                          className="px-1.5 py-0.5 border border-primary text-primary text-[9px] rounded hover:bg-primary/10"
                        >
                          [× Fechar]
                        </button>
                      </div>

                      <div className="p-3 space-y-2 flex-1">
                        <div className="border border-dashed border-primary/50 rounded p-2 bg-primary/5 space-y-1">
                          <div className="font-bold text-[10px] text-foreground">
                            5.1 • Cadastros Auxiliares do App
                          </div>
                          <div className="text-[9px] text-muted-foreground">
                            Concentra as rotas auxiliares (showInSidebar: false) de Finanças, Pessoas e Suprimentos sem poluir a Sidebar.
                          </div>
                        </div>

                        <div className="border border-dashed border-border rounded p-2 space-y-1">
                          <div className="font-bold text-[10px] text-foreground">
                            5.2 • Parâmetros & Visibilidade do Módulo
                          </div>
                          <div className="text-[9px] text-muted-foreground">
                            Body: p-5 (20px) space-y-6 (24px) • Switches is_enabled, audit_mutations e webhooks.
                          </div>
                        </div>

                        <div className="border border-dashed border-border rounded p-2 space-y-1">
                          <div className="font-bold text-[10px] text-foreground">
                            5.3 • Matriz RBAC por Papel
                          </div>
                          <div className="text-[9px] text-muted-foreground">
                            Permissões (view, create, edit, delete, manage) sincronizadas com /equipe/permissoes.
                          </div>
                        </div>
                      </div>

                      <div className="p-2.5 border-t border-dashed border-border bg-muted/20 flex items-center justify-between text-[9px] text-muted-foreground">
                        <span>Footer: p-4 (16px)</span>
                        <span>[Fechar] [Salvar Alterações]</span>
                      </div>
                    </div>
                  )}
                </div>
              </div>
            </div>
          </div>

          {/* TABELA DE ESPECIFICAÇÕES TÉCNICAS DE MEDIDAS, MARGENS E PADDINGS POR ZONA */}
          <div className="overflow-x-auto rounded-lg border border-border bg-card">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="py-2.5 px-3 w-28">Zona</th>
                  <th className="py-2.5 px-3">Componente / Área do Esqueleto</th>
                  <th className="py-2.5 px-3 w-36">Altura (H)</th>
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
                  <td className="py-2 px-3 font-mono">56px (h-14)</td>
                  <td className="py-2 px-3 font-mono">100% da Sidebar</td>
                  <td className="py-2 px-3 font-mono">Padding H: 14px (px-3.5) • Gap: 10px (gap-2.5)</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    h-14 border-b border-border px-3.5 flex items-center
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 1.2</td>
                  <td className="py-2 px-3 font-semibold">Seletor de Workspace</td>
                  <td className="py-2 px-3 font-mono">~44px</td>
                  <td className="py-2 px-3 font-mono">100% da Sidebar</td>
                  <td className="py-2 px-3 font-mono">Padding: 10px × 8px (px-2.5 py-2) • Select: 28px</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    px-2.5 py-2 border-b border-border bg-muted/30
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 1.3</td>
                  <td className="py-2 px-3 font-semibold">Navegação de Slices (&lt;nav&gt;)</td>
                  <td className="py-2 px-3 font-mono">flex-1</td>
                  <td className="py-2 px-3 font-mono">100% da Sidebar</td>
                  <td className="py-2 px-3 font-mono">Nav: px-2 py-1.5 • Item: px-2.5 py-1.5 (14px)</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    px-2 py-1.5 space-y-0.5 text-sm
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 1.4</td>
                  <td className="py-2 px-3 font-semibold">Rodapé de Perfil & Sessão</td>
                  <td className="py-2 px-3 font-mono">~45px</td>
                  <td className="py-2 px-3 font-mono">100% da Sidebar</td>
                  <td className="py-2 px-3 font-mono">Padding: 10px × 8px (px-2.5 py-2) • Avatar: 28x28</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    border-t border-border bg-muted/20 px-2.5 py-2
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 2</td>
                  <td className="py-2 px-3 font-semibold">Topbar Global (&lt;header&gt;)</td>
                  <td className="py-2 px-3 font-mono">56px (h-14)</td>
                  <td className="py-2 px-3 font-mono">calc(100vw - ZONA 1)</td>
                  <td className="py-2 px-3 font-mono">Padding H: 24px (px-6) • Botões: 32x32px (h-8 w-8)</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    h-14 sticky top-0 z-20 border-b bg-card/95 px-6
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 3</td>
                  <td className="py-2 px-3 font-semibold">Sub-Sidebar (&lt;SecondarySidebar /&gt;)</td>
                  <td className="py-2 px-3 font-mono">calc(100vh - 56px)</td>
                  <td className="py-2 px-3 font-mono">224px (w-56) ou 0px</td>
                  <td className="py-2 px-3 font-mono">Busca: p-2.5 (10px) • Nav: px-2 py-2 (13px)</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    w-56 sticky top-14 h-[calc(100vh-3.5rem)] border-r
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 4</td>
                  <td className="py-2 px-3 font-semibold">Área Útil Principal (&lt;main&gt;)</td>
                  <td className="py-2 px-3 font-mono">flex-1 (fluida)</td>
                  <td className="py-2 px-3 font-mono">calc(100vw - Z1 - Z3)</td>
                  <td className="py-2 px-3 font-mono">Padding: 24px (p-6) • Container: max-w-6xl space-y-6</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    flex-1 p-6 bg-background min-w-0
                  </td>
                </tr>
                <tr className="hover:bg-muted/30">
                  <td className="py-2 px-3 font-mono font-bold text-primary">ZONA 4.1</td>
                  <td className="py-2 px-3 font-semibold">Topo (&lt;PageHeader /&gt; | &lt;ListingHeader /&gt;)</td>
                  <td className="py-2 px-3 font-mono">~56px (fluida)</td>
                  <td className="py-2 px-3 font-mono">100% do container</td>
                  <td className="py-2 px-3 font-mono">Padding B: 16px (pb-4) • Gap: 16px • Sem Card</td>
                  <td className="py-2 px-3 font-mono text-[11px] text-muted-foreground">
                    flex items-center justify-between gap-4 border-b pb-4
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
