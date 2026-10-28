import React, { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { useRouter } from "@/core/router";
import { useTheme } from "@/core/theme";
import { useAuth } from "@/features/auth/AuthContext";
import { IconLayout, IconPalette, IconTypography } from "@tabler/icons-react";
import {
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Code2,
  Cpu,
  Square,
} from "lucide-react";

const COLOR_PRESETS = [
  { name: "Blue (Oficial)", color: "#2563eb" },
  { name: "Indigo", color: "#4f46e5" },
  { name: "Emerald", color: "#10b981" },
  { name: "Violet", color: "#7c3aed" },
  { name: "Rose", color: "#f43f5e" },
  { name: "Orange", color: "#ea580c" },
];

function parseRadiusToPx(radiusStr: string | undefined | null): number {
  if (!radiusStr) return 8;
  const trimmed = radiusStr.trim().toLowerCase();
  if (trimmed.endsWith("px")) {
    const val = parseFloat(trimmed);
    return isNaN(val) ? 8 : Math.round(val);
  }
  if (trimmed.endsWith("rem")) {
    const val = parseFloat(trimmed);
    return isNaN(val) ? 8 : Math.round(val * 16);
  }
  const val = parseFloat(trimmed);
  return isNaN(val) ? 8 : Math.round(val);
}

function parseFontScaleToPct(scaleStr: string | undefined | null): number {
  if (!scaleStr) return 100;
  const trimmed = String(scaleStr).trim().toLowerCase();
  if (trimmed.endsWith("%")) {
    const val = parseFloat(trimmed);
    return isNaN(val) ? 100 : Math.min(125, Math.max(85, Math.round(val)));
  }
  const val = parseFloat(trimmed);
  if (isNaN(val)) return 100;
  const pct = val > 10 ? val : val * 100;
  return Math.min(125, Math.max(85, Math.round(pct)));
}

export const ThemesView: React.FC = () => {
  const { activeTheme, systemThemes, updateTheme } = useTheme();
  const { user } = useAuth();
  const { navigate } = useRouter();

  const [selectedSlug, setSelectedSlug] = useState(activeTheme?.theme_slug || "default-react");
  const [primaryColor, setPrimaryColor] = useState(
    activeTheme?.custom_primary_color ||
      activeTheme?.css_variables["--sf-color-primary"] ||
      "#2563eb"
  );
  const [radiusPx, setRadiusPx] = useState<number>(() => {
    const r =
      activeTheme?.tokens_override?.geometry?.border_radius ||
      activeTheme?.tokens?.geometry?.border_radius ||
      activeTheme?.css_variables?.["--sf-radius"];
    return parseRadiusToPx(r);
  });
  const [fontScalePct, setFontScalePct] = useState<number>(() => {
    const s =
      activeTheme?.tokens_override?.typography?.font_scale ||
      activeTheme?.tokens?.typography?.font_scale ||
      activeTheme?.css_variables?.["--sf-font-scale"];
    return parseFontScaleToPct(s);
  });
  const [logoUrl, setLogoUrl] = useState(activeTheme?.custom_logo_url || "");
  const [customCss, setCustomCss] = useState(activeTheme?.custom_css || "");
  const [showEngineDetails, setShowEngineDetails] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [savedSuccess, setSavedSuccess] = useState(false);

  useEffect(() => {
    if (activeTheme) {
      setSelectedSlug(activeTheme.theme_slug || "default-react");
      setPrimaryColor(
        activeTheme.custom_primary_color ||
          activeTheme.css_variables["--sf-color-primary"] ||
          "#2563eb"
      );
      setLogoUrl(activeTheme.custom_logo_url || "");
      setCustomCss(activeTheme.custom_css || "");
      const r =
        activeTheme.tokens_override?.geometry?.border_radius ||
        activeTheme.tokens?.geometry?.border_radius ||
        activeTheme.css_variables?.["--sf-radius"];
      if (r !== undefined && r !== null) {
        setRadiusPx(parseRadiusToPx(r));
      }
      const s =
        activeTheme.tokens_override?.typography?.font_scale ||
        activeTheme.tokens?.typography?.font_scale ||
        activeTheme.css_variables?.["--sf-font-scale"];
      if (s !== undefined && s !== null) {
        setFontScalePct(parseFontScaleToPct(s));
      }
    }
  }, [activeTheme]);

  const handleFontScaleChange = (nextPct: number) => {
    const clamped = Math.min(125, Math.max(85, nextPct));
    setFontScalePct(clamped);
    if (typeof document !== "undefined") {
      document.documentElement.style.setProperty(
        "--sf-font-scale",
        String(Number((clamped / 100).toFixed(4)))
      );
    }
  };

  const handleSaveTheme = async (e: React.FormEvent) => {
    e.preventDefault();
    setIsSaving(true);
    setSavedSuccess(false);
    try {
      const existingGeometry = activeTheme?.tokens_override?.geometry || {};
      const existingTypography = activeTheme?.tokens_override?.typography || {};
      const scaleFactor = Number((fontScalePct / 100).toFixed(4));
      const basePx = `${Number((16 * scaleFactor).toFixed(1))}px`;
      const updatedTokensOverride = {
        ...(activeTheme?.tokens_override || {}),
        geometry: {
          ...existingGeometry,
          border_radius: `${radiusPx}px`,
        },
        typography: {
          ...existingTypography,
          font_scale: `${fontScalePct}%`,
          font_size_base: basePx,
        },
      };

      await updateTheme({
        theme_slug: selectedSlug,
        custom_primary_color: primaryColor,
        custom_logo_url: logoUrl || null,
        custom_css: customCss || null,
        tokens_override: updatedTokensOverride,
      });
      setSavedSuccess(true);
      setTimeout(() => setSavedSuccess(false), 3000);
    } catch (err) {
      console.error("Erro ao salvar personalização do tema:", err);
    } finally {
      setIsSaving(false);
    }
  };

  const handleSwitchThemeSlug = (slug: string) => {
    setSelectedSlug(slug);
  };

  const currentEngine = systemThemes.find((t) => t.slug === selectedSlug) || systemThemes[0];

  return (
    <div className="space-y-6">
      <PageHeader
        pretitle="Operador do Tenant • Identidade Visual"
        title="Temas & White-Labeling Agnóstico"
        subtitle="Conecte múltiplos motores visuais (React, Vue, Svelte, micro-frontends) e personalize cores, logo e estilos por tenant."
        icon={<IconPalette size={22} />}
        actions={
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => navigate("/design-system")}
            className="text-xs h-8 gap-1.5 shrink-0"
          >
            <IconLayout size={14} className="text-primary" />
            <span>Catálogo Design.md & UI (/design-system)</span>
          </Button>
        }
      />

      {savedSuccess && (
        <div className="bg-green-500/10 border border-green-500/30 text-green-700 dark:text-green-300 p-3 rounded-lg text-xs flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 text-green-500" />
          <span>Configurações visuais salvas e propagadas dinamicamente para os Design Tokens do tenant!</span>
        </div>
      )}

      {/* Barra Compacta de Motores & Temas */}
      <div className="bg-card border border-border rounded-lg p-3 px-4 shadow-2xs space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center space-x-3">
            <div className="p-2 rounded-md bg-primary/10 text-primary">
              <Cpu className="h-4 w-4" />
            </div>
            <div>
              <div className="flex items-center space-x-2">
                <span className="text-xs font-semibold text-foreground">
                  {currentEngine?.name || "SoftForge Default React"}
                </span>
                <span className="font-mono text-[10px] uppercase text-muted-foreground">
                  ({currentEngine?.engine || "react"})
                </span>
              </div>
              <p className="text-[11px] text-muted-foreground mt-0.5">
                <code>{currentEngine?.slug || selectedSlug}</code> • v{currentEngine?.version || "1.0.0"} • {currentEngine?.description || "Motor oficial padrão em React 18, Vite e Tailwind CSS"}
              </p>
            </div>
          </div>

          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => setShowEngineDetails(!showEngineDetails)}
            className="text-xs h-8 gap-1.5 self-start sm:self-center shrink-0"
          >
            <span>{showEngineDetails ? "Ocultar Motores" : "Alternar Motor"}</span>
            {showEngineDetails ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </Button>
        </div>

        {/* Detalhes expandidos sob demanda */}
        {showEngineDetails && (
          <div className="pt-3 border-t border-border/60 grid grid-cols-1 md:grid-cols-2 gap-3 animate-in fade-in duration-200">
            {systemThemes.map((theme) => {
              const isSelected = selectedSlug === theme.slug;
              return (
                <div
                  key={theme.slug}
                  onClick={() => handleSwitchThemeSlug(theme.slug)}
                  className={`cursor-pointer p-3 rounded-lg border text-xs transition-all flex flex-col justify-between ${
                    isSelected
                      ? "border-primary ring-1 ring-primary bg-primary/5 shadow-2xs"
                      : "border-border hover:border-primary/50 bg-background"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="font-semibold text-foreground flex items-center gap-1.5">
                        {theme.name}
                        {isSelected && <Check className="h-3.5 w-3.5 text-primary" />}
                      </div>
                      <div className="text-[10px] text-muted-foreground font-mono mt-0.5">
                        {theme.slug} • v{theme.version}
                      </div>
                    </div>
                    <span className="font-mono text-[10px] uppercase text-muted-foreground">
                      {theme.engine}
                    </span>
                  </div>
                  <p className="text-[11px] text-muted-foreground mt-2 line-clamp-2">
                    {theme.description || "Sem descrição informada no manifesto."}
                  </p>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Customização de White-Labeling */}
      <Card className="border-border">
        <CardHeader>
          <CardTitle className="text-lg">Customização de Identidade Visual (Tenant)</CardTitle>
          <CardDescription className="text-xs">
            Ajuste a cor primária, o arredondamento dos cantos e a marca. Os Design Tokens Universais (<code>--sf-*</code>) serão atualizados em tempo real.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSaveTheme} className="space-y-6">
            {/* Seletor de Cores */}
            <div className="space-y-3">
              <label className="text-xs font-semibold uppercase text-muted-foreground block">
                Cor Primária do Tenant
              </label>
              <div className="flex flex-wrap items-center gap-3">
                {COLOR_PRESETS.map((p) => (
                  <button
                    key={p.color}
                    type="button"
                    onClick={() => setPrimaryColor(p.color)}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-full border text-xs font-medium transition-transform hover:scale-105"
                    style={{ borderColor: p.color }}
                  >
                    <span
                      className="w-3.5 h-3.5 rounded-full"
                      style={{ backgroundColor: p.color }}
                    />
                    <span>{p.name}</span>
                    {primaryColor.toLowerCase() === p.color.toLowerCase() && (
                      <Check className="h-3 w-3 ml-1" />
                    )}
                  </button>
                ))}

                <div className="flex items-center gap-2 ml-auto">
                  <span className="text-xs text-muted-foreground">Personalizada:</span>
                  <input
                    type="color"
                    value={primaryColor}
                    onChange={(e) => setPrimaryColor(e.target.value)}
                    className="h-8 w-12 rounded cursor-pointer border p-0.5 bg-background"
                  />
                  <code className="text-xs font-mono">{primaryColor}</code>
                </div>
              </div>
            </div>

            {/* Intensidade do Arredondamento dos Cantos */}
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <label className="text-xs font-semibold uppercase text-muted-foreground flex items-center gap-1.5">
                  <Square className="h-4 w-4" />
                  Intensidade do Arredondamento dos Cantos (Border Radius)
                </label>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-muted-foreground font-mono">Valor:</span>
                  <div className="flex items-center">
                    <input
                      type="number"
                      min={0}
                      max={24}
                      value={radiusPx}
                      onChange={(e) => {
                        const val = Math.min(24, Math.max(0, parseInt(e.target.value) || 0));
                        setRadiusPx(val);
                      }}
                      className="w-14 h-8 px-2 text-center text-xs font-mono font-semibold rounded border bg-background focus:ring-1 focus:ring-primary focus:outline-none"
                    />
                    <span className="text-xs font-mono text-muted-foreground ml-1">px</span>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-4 bg-muted/20 p-3 rounded-lg border border-border/60">
                <div className="flex-1 space-y-1">
                  <input
                    type="range"
                    min={0}
                    max={24}
                    step={1}
                    value={radiusPx}
                    onChange={(e) => setRadiusPx(parseInt(e.target.value))}
                    className="w-full accent-primary h-2 bg-muted rounded-lg cursor-pointer"
                  />
                  <div className="flex justify-between text-[10px] text-muted-foreground font-mono">
                    <span>0px (Quadrado)</span>
                    <span>4px</span>
                    <span>8px (Padrão)</span>
                    <span>16px</span>
                    <span>24px (Máximo)</span>
                  </div>
                </div>

                {/* Mini preview do canto */}
                <div className="flex flex-col items-center gap-1 pl-3 border-l border-border/60">
                  <div
                    className="w-10 h-10 bg-primary/20 border-2 border-primary flex items-center justify-center transition-all duration-150"
                    style={{ borderRadius: `${radiusPx}px` }}
                  >
                    <div className="w-2.5 h-2.5 bg-primary rounded-full opacity-60" />
                  </div>
                  <span className="text-[10px] font-mono text-muted-foreground">{radiusPx}px</span>
                </div>
              </div>
              <p className="text-[11px] text-muted-foreground">
                Controla o arredondamento dos elementos no site inteiro (cards, botões, inputs, modais e abas). Ao selecionar <code>0px</code>, todos os cantos ficam 100% quadrados.
              </p>
            </div>

            {/* Escala Global de Tipografia / Tamanho das Fontes */}
            <div className="space-y-3">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <label className="text-xs font-semibold uppercase text-muted-foreground flex items-center gap-1.5">
                  <IconTypography size={16} />
                  Escala Global de Tipografia (Tamanho das Fontes)
                </label>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-muted-foreground font-mono">
                    Base ({Number((16 * (fontScalePct / 100)).toFixed(1))}px):
                  </span>
                  <div className="flex items-center">
                    <input
                      type="number"
                      min={85}
                      max={125}
                      value={fontScalePct}
                      onChange={(e) => {
                        const val = parseInt(e.target.value) || 100;
                        handleFontScaleChange(val);
                      }}
                      className="w-16 h-8 px-2 text-center text-xs font-mono font-semibold rounded border bg-background focus:ring-1 focus:ring-primary focus:outline-none"
                    />
                    <span className="text-xs font-mono text-muted-foreground ml-1">%</span>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-4 bg-muted/20 p-3 rounded-lg border border-border/60">
                <div className="flex-1 space-y-1">
                  <input
                    type="range"
                    min={85}
                    max={125}
                    step={1}
                    value={fontScalePct}
                    onChange={(e) => handleFontScaleChange(parseInt(e.target.value))}
                    className="w-full accent-primary h-2 bg-muted rounded-lg cursor-pointer"
                  />
                  <div className="flex justify-between text-[10px] text-muted-foreground font-mono">
                    <span>85% (Compacta)</span>
                    <span>95%</span>
                    <span>100% (Padrão 16px)</span>
                    <span>110%</span>
                    <span>125% (Ampliada)</span>
                  </div>
                </div>

                {/* Mini preview da escala de fonte */}
                <div className="flex flex-col items-center gap-1 pl-3 border-l border-border/60">
                  <div className="w-10 h-10 rounded-md bg-primary/20 border-2 border-primary flex items-center justify-center transition-all duration-150">
                    <span
                      className="font-bold text-primary leading-none select-none transition-all duration-150"
                      style={{ fontSize: `${Math.round(14 * (fontScalePct / 100))}px` }}
                    >
                      Aa
                    </span>
                  </div>
                  <span className="text-[10px] font-mono text-muted-foreground">{fontScalePct}%</span>
                </div>
              </div>
              <p className="text-[11px] text-muted-foreground">
                Define a escala global padrão para todos os usuários do workspace (<code>--sf-font-scale</code> em títulos, menus laterais, tabelas, inputs e códigos) sem alterar as larguras estruturais do layout. Cada usuário também pode ajustar uma escala exclusiva para a própria sessão em{" "}
                <button
                  type="button"
                  onClick={() => navigate("/perfil")}
                  className="text-primary font-semibold underline hover:opacity-80"
                >
                  /perfil
                </button>
                {user?.preferred_font_scale ? (
                  <span>
                    {" "}
                    (sua sessão atual usa override individual de <code>{user.preferred_font_scale}</code>).
                  </span>
                ) : (
                  "."
                )}
              </p>
            </div>

            {/* URL do Logotipo */}
            <div className="space-y-2">
              <label className="text-xs font-semibold uppercase text-muted-foreground block">
                URL do Logotipo Customizado
              </label>
              <Input
                placeholder="https://cdn.seuservico.com/logos/meu-tenant.png"
                value={logoUrl}
                onChange={(e) => setLogoUrl(e.target.value)}
                className="text-xs"
              />
              <p className="text-[11px] text-muted-foreground">
                Se informado, substituirá a logo padrão na barra lateral e nas telas do sistema.
              </p>
            </div>

            {/* CSS Customizado */}
            <div className="space-y-2">
              <label className="text-xs font-semibold uppercase text-muted-foreground block flex items-center gap-1.5">
                <Code2 className="h-4 w-4" />
                CSS Personalizado Injetado
              </label>
              <textarea
                rows={3}
                placeholder="/* Adicione regras CSS específicas para este workspace */"
                value={customCss}
                onChange={(e) => setCustomCss(e.target.value)}
                className="w-full bg-background border rounded-md p-3 font-mono text-xs focus:ring-1 focus:ring-primary focus:outline-none"
              />
            </div>

            <Button type="submit" disabled={isSaving} className="gap-2">
              {isSaving ? "Salvando Alterações..." : "Salvar & Aplicar Tema no Workspace"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
};
