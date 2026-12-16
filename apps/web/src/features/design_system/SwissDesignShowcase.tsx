import React, { useState } from "react";
import { IconMoon, IconSun } from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageHeader } from "@/components/ui/page-header";
import { type SwissDesignSectionMeta } from "./meta";
import { SWISS_DESIGN_MD_RAW, SWISS_PALETTE_TOKENS } from "./swissDesignSpec";

export interface SwissDesignShowcaseProps {
  activeSection: SwissDesignSectionMeta;
  renderDocumentBox: (title: string, markdown: string) => React.ReactNode;
}

export const SwissDesignShowcase: React.FC<SwissDesignShowcaseProps> = ({
  activeSection,
  renderDocumentBox,
}) => {
  const [previewMode, setPreviewMode] = useState<"light" | "dark">("light");
  const isDark = previewMode === "dark";

  const surfaceShell = isDark
    ? "bg-[#0c0a09] text-[#fafaf9] border-[#292524]"
    : "bg-[#fafaf9] text-[#1c1917] border-[#e7e5e4]";
  const surfacePanel = isDark
    ? "bg-[#1c1917] border-[#292524]"
    : "bg-[#f5f5f4] border-[#e7e5e4]";
  const hairline = isDark ? "border-[#292524]" : "border-[#e7e5e4]";
  const mutedText = isDark ? "text-[#a8a29e]" : "text-[#57534e]";
  const primaryBtn = isDark
    ? "bg-[#fafaf9] text-[#0c0a09]"
    : "bg-[#1c1917] text-[#fafaf9]";

  const renderModeSwitcher = () => (
    <div
      className="inline-flex items-center border border-border bg-background p-0.5 rounded-none"
      role="group"
      aria-label="Alternar modo de visualização suíça"
    >
      <Button
        type="button"
        size="sm"
        variant={!isDark ? "default" : "ghost"}
        className="h-7 px-2.5 text-xs rounded-none"
        onClick={() => setPreviewMode("light")}
      >
        <IconSun size={13} className="mr-1.5" />
        Modo Claro
      </Button>
      <Button
        type="button"
        size="sm"
        variant={isDark ? "default" : "ghost"}
        className="h-7 px-2.5 text-xs rounded-none"
        onClick={() => setPreviewMode("dark")}
      >
        <IconMoon size={13} className="mr-1.5" />
        Modo Escuro
      </Button>
    </div>
  );

  return (
    <div>
      <PageHeader
        title={activeSection.title}
        subtitle={activeSection.summary}
        hideSliceSettings
      />

      <div className="w-full space-y-5">
        {activeSection.id === "swiss-md" && (
          <div className="space-y-5">
            {renderDocumentBox("SWISS_DESIGN.md", SWISS_DESIGN_MD_RAW)}
          </div>
        )}

        {activeSection.id === "tokens-tema" && (
          <div className="space-y-5">
            <Card className="border-border">
              <CardHeader className="flex flex-row items-center justify-between gap-3">
                <CardTitle className="text-sm font-bold">
                  Escala Monocromática Stone
                </CardTitle>
                {renderModeSwitcher()}
              </CardHeader>
              <CardContent className="space-y-4">
                <div
                  data-testid="swiss-theme-preview"
                  data-theme-mode={previewMode}
                  className={`border p-5 transition-colors rounded-none ${surfaceShell}`}
                >
                  <div className={`flex flex-wrap items-center justify-between gap-3 pb-4 border-b ${hairline}`}>
                    <div>
                      <p className={`text-[10px] font-mono uppercase tracking-widest ${mutedText}`}>
                        Paleta Oficial ({isDark ? "Modo Escuro" : "Modo Claro Padrão"})
                      </p>
                      <h3 className="text-base font-bold tracking-tight mt-0.5">
                        Contraste Monocromático com Fotografia em Destaque
                      </h3>
                    </div>
                    <span className={`px-3 py-1.5 text-xs font-semibold ${primaryBtn}`}>
                      Ação Primária
                    </span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3 pt-4">
                    {SWISS_PALETTE_TOKENS.map((tok) => {
                      const hex = isDark ? tok.darkHex : tok.lightHex;
                      const tokenName = isDark ? tok.darkClass : tok.lightClass;
                      return (
                        <div
                          key={tok.role}
                          className={`border p-3 rounded-none ${surfacePanel}`}
                        >
                          <div
                            className={`h-10 border mb-2.5 flex items-center justify-between px-2.5 text-[11px] font-mono ${hairline}`}
                            style={{
                              backgroundColor: hex,
                              color:
                                hex === "#0c0a09" || hex === "#1c1917" || hex === "#292524"
                                  ? "#fafaf9"
                                  : "#1c1917",
                            }}
                          >
                            <span>{tokenName}</span>
                            <span>{hex}</span>
                          </div>
                          <p className="text-xs font-semibold">{tok.role}</p>
                          <p className={`text-[11px] font-mono mt-0.5 ${mutedText}`}>
                            {tok.cssVar}
                          </p>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        )}

        {activeSection.id === "tipografia-grid" && (
          <div className="space-y-5">
            <Card className="border-border">
              <CardHeader className="flex flex-row items-center justify-between gap-3">
                <CardTitle className="text-sm font-bold">
                  IBM Plex Sans, IBM Plex Mono e Grid de 12 Colunas
                </CardTitle>
                {renderModeSwitcher()}
              </CardHeader>
              <CardContent className="space-y-4">
                <div className={`border p-5 space-y-5 rounded-none ${surfaceShell}`}>
                  <div className={`grid grid-cols-1 md:grid-cols-2 gap-4 pb-4 border-b ${hairline}`}>
                    <div className={`border p-4 ${surfacePanel}`}>
                      <p className={`text-[10px] font-mono uppercase tracking-widest ${mutedText}`}>
                        Editorial e Interface · IBM Plex Sans
                      </p>
                      <p className="text-2xl font-bold tracking-tight mt-2">
                        Toyota Corolla XEi 2.0
                      </p>
                      <p className={`text-xs mt-1 ${mutedText}`}>
                        Títulos compactos com tracking-tight, rótulos retos e corpo legível em 14px.
                      </p>
                    </div>
                    <div className={`border p-4 ${surfacePanel}`}>
                      <p className={`text-[10px] font-mono uppercase tracking-widest ${mutedText}`}>
                        Dados Tabulares · IBM Plex Mono (tabular-nums)
                      </p>
                      <div className="mt-2 space-y-1 font-mono tabular-nums text-sm">
                        <div className="flex justify-between">
                          <span className={mutedText}>Preço Pedido</span>
                          <span className="font-semibold">R$ 134.900,00</span>
                        </div>
                        <div className="flex justify-between">
                          <span className={mutedText}>Referência FIPE</span>
                          <span>R$ 138.250,00</span>
                        </div>
                        <div className="flex justify-between">
                          <span className={mutedText}>Hodômetro</span>
                          <span>28.400 km</span>
                        </div>
                      </div>
                    </div>
                  </div>

                  <div>
                    <p className={`text-[10px] font-mono uppercase tracking-widest mb-2 ${mutedText}`}>
                      Grid Estrutural (12 Colunas Desktop)
                    </p>
                    <div className="grid grid-cols-12 gap-2">
                      {Array.from({ length: 12 }, (_, idx) => (
                        <div
                          key={idx}
                          className={`border py-2 text-center font-mono text-[11px] tabular-nums ${surfacePanel}`}
                        >
                          {String(idx + 1).padStart(2, "0")}
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        )}

        {activeSection.id === "site-publico" && (
          <div className="space-y-5">
            <Card className="border-border">
              <CardHeader className="flex flex-row items-center justify-between gap-3">
                <CardTitle className="text-sm font-bold">
                  Vitrine Pública White-Label (Marketplace e Ficha do Veículo)
                </CardTitle>
                {renderModeSwitcher()}
              </CardHeader>
              <CardContent>
                <div
                  data-testid="swiss-public-site-preview"
                  className={`border rounded-none ${surfaceShell}`}
                >
                  <div className={`flex flex-wrap items-center justify-between gap-3 px-5 py-3 border-b ${hairline}`}>
                    <span className="text-xs font-bold uppercase tracking-[0.22em]">
                      CARROZ
                    </span>
                    <div className="flex items-center gap-3 text-xs">
                      <span className={mutedText}>Vitrine Nacional</span>
                      <span className={`px-2.5 py-1 font-medium border ${hairline}`}>
                        Entrar
                      </span>
                      <span className={`px-2.5 py-1 font-semibold ${primaryBtn}`}>
                        Criar Conta
                      </span>
                    </div>
                  </div>

                  <div className={`grid grid-cols-12 gap-3 p-5 border-b ${hairline} ${surfacePanel}`}>
                    <div className={`col-span-12 md:col-span-6 border px-3 py-2 text-xs ${surfaceShell}`}>
                      Buscar modelo, marca ou versão
                    </div>
                    <div className={`col-span-6 md:col-span-3 border px-3 py-2 text-xs ${surfaceShell}`}>
                      Todas as marcas
                    </div>
                    <div className={`col-span-6 md:col-span-3 border px-3 py-2 text-xs font-mono ${surfaceShell}`}>
                      UF · Todos
                    </div>
                  </div>

                  <div className="grid grid-cols-12 gap-4 p-5">
                    <div className={`col-span-12 md:col-span-6 border ${hairline}`}>
                      <div className={`aspect-[16/10] border-b flex items-center justify-center ${hairline} ${surfacePanel}`}>
                        <span className={`text-[11px] font-mono uppercase tracking-wider ${mutedText}`}>
                          Fotografia do Veículo (Único Ponto Cromático)
                        </span>
                      </div>
                      <div className="p-4 space-y-2">
                        <div className="flex items-baseline justify-between gap-2">
                          <h4 className="text-sm font-bold tracking-tight">
                            Honda Civic Touring 1.5
                          </h4>
                          <span className="font-mono text-sm font-semibold tabular-nums">
                            R$ 149.800,00
                          </span>
                        </div>
                        <div className={`flex items-center justify-between text-xs font-mono tabular-nums ${mutedText}`}>
                          <span>2022 · 31.200 km · Automático</span>
                          <span>São Paulo, SP</span>
                        </div>
                      </div>
                    </div>

                    <div className={`col-span-12 md:col-span-6 border p-4 space-y-3 ${hairline}`}>
                      <p className={`text-[10px] font-mono uppercase tracking-widest ${mutedText}`}>
                        Ficha Técnica e Proposta
                      </p>
                      <div className={`divide-y border-y font-mono text-xs tabular-nums ${hairline}`}>
                        <div className="py-2 flex justify-between">
                          <span className={mutedText}>Referência FIPE</span>
                          <span>R$ 152.410,00</span>
                        </div>
                        <div className="py-2 flex justify-between">
                          <span className={mutedText}>Combustível</span>
                          <span>Gasolina</span>
                        </div>
                        <div className="py-2 flex justify-between">
                          <span className={mutedText}>Proposta com Troca</span>
                          <span>Habilitada</span>
                        </div>
                      </div>
                      <div className="flex gap-2 pt-1">
                        <span className={`flex-1 py-2 text-center text-xs font-semibold ${primaryBtn}`}>
                          Chamar no WhatsApp
                        </span>
                        <span className={`px-3 py-2 text-xs border ${hairline}`}>
                          Enviar Proposta
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        )}

        {activeSection.id === "painel-loja" && (
          <div className="space-y-5">
            <Card className="border-border">
              <CardHeader className="flex flex-row items-center justify-between gap-3">
                <CardTitle className="text-sm font-bold">
                  Painel Operacional da Loja em Design Suíço
                </CardTitle>
                {renderModeSwitcher()}
              </CardHeader>
              <CardContent>
                <div
                  data-testid="swiss-store-panel-preview"
                  className={`border grid grid-cols-12 rounded-none ${surfaceShell}`}
                >
                  <aside className={`col-span-12 md:col-span-3 border-b md:border-b-0 md:border-r p-4 space-y-3 ${hairline} ${surfacePanel}`}>
                    <p className="text-xs font-bold uppercase tracking-widest">
                      Prime Motors
                    </p>
                    <nav className="space-y-1 text-xs">
                      <div className={`px-2.5 py-1.5 font-semibold ${primaryBtn}`}>
                        Estoque
                      </div>
                      <div className={`px-2.5 py-1.5 ${mutedText}`}>Leads</div>
                      <div className={`px-2.5 py-1.5 ${mutedText}`}>Propostas</div>
                      <div className={`px-2.5 py-1.5 ${mutedText}`}>Vendas</div>
                      <div className={`px-2.5 py-1.5 ${mutedText}`}>Loja</div>
                    </nav>
                  </aside>

                  <div className="col-span-12 md:col-span-9 p-4 space-y-4">
                    <div className={`grid grid-cols-2 sm:grid-cols-4 border divide-x ${hairline}`}>
                      {[
                        { label: "Disponíveis", value: "18" },
                        { label: "Preparação", value: "04" },
                        { label: "Reservados", value: "02" },
                        { label: "Vendidos", value: "31" },
                      ].map((kpi) => (
                        <div key={kpi.label} className="p-3">
                          <p className={`text-[10px] font-mono uppercase tracking-wider ${mutedText}`}>
                            {kpi.label}
                          </p>
                          <p className="text-lg font-mono font-bold tabular-nums mt-0.5">
                            {kpi.value}
                          </p>
                        </div>
                      ))}
                    </div>

                    <div className={`border overflow-x-auto ${hairline}`}>
                      <table className="w-full text-left text-xs border-collapse">
                        <thead>
                          <tr className={`border-b text-[10px] font-mono uppercase tracking-wider ${hairline} ${surfacePanel} ${mutedText}`}>
                            <th className="px-3 py-2">Veículo</th>
                            <th className="px-3 py-2">Status</th>
                            <th className="px-3 py-2 text-right">Custo</th>
                            <th className="px-3 py-2 text-right">Preço</th>
                          </tr>
                        </thead>
                        <tbody className={`divide-y font-mono tabular-nums ${hairline}`}>
                          <tr>
                            <td className="px-3 py-2.5 font-sans font-medium">
                              Jeep Compass Longitude
                            </td>
                            <td className="px-3 py-2.5">Disponível</td>
                            <td className="px-3 py-2.5 text-right">R$ 118.000,00</td>
                            <td className="px-3 py-2.5 text-right font-semibold">
                              R$ 132.900,00
                            </td>
                          </tr>
                          <tr>
                            <td className="px-3 py-2.5 font-sans font-medium">
                              VW Polo Highline TSI
                            </td>
                            <td className="px-3 py-2.5">Preparação</td>
                            <td className="px-3 py-2.5 text-right">R$ 79.500,00</td>
                            <td className="px-3 py-2.5 text-right font-semibold">
                              R$ 89.900,00
                            </td>
                          </tr>
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        )}
      </div>
    </div>
  );
};
