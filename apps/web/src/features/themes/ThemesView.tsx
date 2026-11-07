import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconCheck,
  IconChevronDown,
  IconChevronUp,
  IconCode,
  IconCpu,
  IconDeviceFloppy,
  IconLogin,
  IconPalette,
  IconPhoto,
  IconRefresh,
  IconSquare,
  IconTypography,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { PageHeader } from "@/components/ui/page-header";
import { Switch } from "@/components/ui/switch";
import { useRouter } from "@/core/router";
import { useTheme } from "@/core/theme";
import { useAuth } from "@/features/auth/AuthContext";
import { type FeatureMetadata, type SubNavGroup } from "@/features/registry";
import { type TenantProfileData } from "@/features/tenant_branding/TenantBrandingView";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const APPEARANCE_SUB_NAV: SubNavGroup[] = [
  {
    id: "aparencia-sistema",
    label: "Aparência",
    items: [
      {
        id: "cores",
        title: "Tema & Cores",
        summary: "Cor primária, cantos, escala de fonte e CSS",
        icon: IconPalette,
      },
      {
        id: "login",
        title: "Tela de Login",
        summary: "Slogan, capa de fundo, opções e pré-visualização",
        icon: IconLogin,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "themes",
  appId: "core",
  slug: "temas",
  aliases: ["aparencia", "themes", "cores"],
  label: "Aparência",
  icon: IconPalette,
  category: "core",
  order: 110,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção de aparência...",
  subNav: APPEARANCE_SUB_NAV,
};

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
  const { activeTheme, systemThemes, updateTheme, refreshTheme } = useTheme();
  const { activeWorkspace } = useWorkspaces();
  const { user } = useAuth();
  const { segments, navigate } = useRouter();

  const activeSection = useMemo(() => {
    const sub = (segments[1] || "cores").toLowerCase();
    return sub === "login" ? "login" : "cores";
  }, [segments]);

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

  // Estado da subseção Tela de Login (/temas/login)
  const [profileLoading, setProfileLoading] = useState(false);
  const [profileSaving, setProfileSaving] = useState(false);
  const [profileSavedOk, setProfileSavedOk] = useState(false);
  const [profileError, setProfileError] = useState<string | null>(null);
  const [tenantProfile, setTenantProfile] = useState<TenantProfileData | null>(null);
  const [loginHeadline, setLoginHeadline] = useState(
    "Gestão Integrada de Operações, Suprimentos e Finanças"
  );
  const [loginSubtitle, setLoginSubtitle] = useState(
    "Acesse sua conta corporativa para gerenciar processos, equipes e indicadores."
  );
  const [loginBgUrl, setLoginBgUrl] = useState("");
  const [allowPublicRegister, setAllowPublicRegister] = useState(false);
  const [showDocsLink, setShowDocsLink] = useState(false);
  const bgInputRef = useRef<HTMLInputElement>(null);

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

  const loadTenantProfile = useCallback(async () => {
    if (!activeWorkspace?.id) return;
    setProfileLoading(true);
    setProfileError(null);
    try {
      const res = await AXIOS_INSTANCE.get<TenantProfileData>(
        `/api/v1/workspaces/${activeWorkspace.id}/tenant-profile`
      );
      const d = res.data;
      setTenantProfile(d);
      setLoginHeadline(
        d.login_headline || "Gestão Integrada de Operações, Suprimentos e Finanças"
      );
      setLoginSubtitle(
        d.login_subtitle ||
          "Acesse sua conta corporativa para gerenciar processos, equipes e indicadores."
      );
      setLoginBgUrl(d.login_bg_url || "");
      setAllowPublicRegister(Boolean(d.allow_public_register));
      setShowDocsLink(Boolean(d.show_docs_link));
    } catch (err: any) {
      setProfileError(
        err?.response?.data?.message || "Erro ao carregar configurações do login."
      );
    } finally {
      setProfileLoading(false);
    }
  }, [activeWorkspace?.id]);

  useEffect(() => {
    loadTenantProfile();
  }, [loadTenantProfile]);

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

  const handleImageFile = (
    file: File | undefined,
    onLoaded: (dataUri: string) => void
  ) => {
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      setProfileError("A imagem deve ter no máximo 2 MB.");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        onLoaded(reader.result);
      }
    };
    reader.readAsDataURL(file);
  };

  const handleSaveLoginAppearance = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id) return;
    setProfileSaving(true);
    setProfileSavedOk(false);
    setProfileError(null);
    try {
      const payload: TenantProfileData = {
        trade_name: tenantProfile?.trade_name || activeWorkspace.name,
        legal_name:
          tenantProfile?.legal_name ||
          tenantProfile?.trade_name ||
          activeWorkspace.name,
        cnpj: tenantProfile?.cnpj || null,
        logo_url: tenantProfile?.logo_url || logoUrl || null,
        login_headline:
          loginHeadline.trim() ||
          "Gestão Integrada de Operações, Suprimentos e Finanças",
        login_subtitle:
          loginSubtitle.trim() ||
          "Acesse sua conta corporativa para gerenciar processos, equipes e indicadores.",
        login_bg_url: loginBgUrl.trim() || null,
        support_email: tenantProfile?.support_email || null,
        support_phone: tenantProfile?.support_phone || null,
        website_url: tenantProfile?.website_url || null,
        allow_public_register: allowPublicRegister,
        show_docs_link: showDocsLink,
      };

      const res = await AXIOS_INSTANCE.put<TenantProfileData>(
        `/api/v1/workspaces/${activeWorkspace.id}/tenant-profile`,
        payload
      );
      setTenantProfile(res.data);
      await refreshTheme();
      setProfileSavedOk(true);
      setTimeout(() => setProfileSavedOk(false), 3000);
    } catch (err: any) {
      setProfileError(
        err?.response?.data?.message || "Não foi possível salvar a tela de login."
      );
    } finally {
      setProfileSaving(false);
    }
  };

  const handleSwitchThemeSlug = (slug: string) => {
    setSelectedSlug(slug);
  };

  const currentEngine =
    systemThemes.find((t) => t.slug === selectedSlug) || systemThemes[0];

  const previewTradeName = tenantProfile?.trade_name || activeWorkspace?.name || "Rede Pronta";
  const previewLegalName = tenantProfile?.legal_name || previewTradeName;
  const previewLogoUrl = tenantProfile?.logo_url || logoUrl || "";

  if (activeSection === "login") {
    return (
      <div className="space-y-6">
        <PageHeader
          title="Tela de Login"
          subtitle="Textos, capa de fundo e opções exibidos na tela de entrada."
          actions={
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={loadTenantProfile}
                disabled={profileLoading}
              >
                <IconRefresh
                  size={15}
                  className={profileLoading ? "animate-spin" : ""}
                />
                <span>Atualizar</span>
              </Button>
              <Button
                type="button"
                size="sm"
                onClick={handleSaveLoginAppearance}
                disabled={profileSaving}
              >
                <IconDeviceFloppy size={15} />
                <span>{profileSaving ? "Salvando..." : "Salvar"}</span>
              </Button>
            </div>
          }
        />

        {profileSavedOk && (
          <div className="flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
            <IconCheck size={15} />
            <span>Aparência da tela de login atualizada.</span>
          </div>
        )}

        {profileError && (
          <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs font-medium text-destructive">
            {profileError}
          </div>
        )}

        <form
          onSubmit={handleSaveLoginAppearance}
          className="grid grid-cols-1 lg:grid-cols-12 gap-6"
        >
          <div className="lg:col-span-7 space-y-6">
            <Card className="border-border">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm flex items-center gap-2">
                  <IconLogin size={16} className="text-primary" />
                  <span>Personalização da Tela de Login</span>
                </CardTitle>
                <CardDescription className="text-xs">
                  Textos do painel institucional à esquerda e opções de acesso na tela de entrada.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Slogan / Título Principal
                  </label>
                  <ClearableInput
                    value={loginHeadline}
                    onChange={(e) => setLoginHeadline(e.target.value)}
                    onClear={() => setLoginHeadline("")}
                    placeholder="Gestão Integrada de Operações, Suprimentos e Finanças"
                  />
                </div>

                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Mensagem de Apoio
                  </label>
                  <ClearableInput
                    value={loginSubtitle}
                    onChange={(e) => setLoginSubtitle(e.target.value)}
                    onClear={() => setLoginSubtitle("")}
                    placeholder="Acesse sua conta corporativa para gerenciar processos, equipes e indicadores."
                  />
                </div>

                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Imagem de Capa do Painel Esquerdo (Opcional)
                  </label>
                  <div className="flex items-center gap-2">
                    <input
                      ref={bgInputRef}
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      className="hidden"
                      onChange={(e) => {
                        handleImageFile(e.target.files?.[0], setLoginBgUrl);
                        e.target.value = "";
                      }}
                    />
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => bgInputRef.current?.click()}
                    >
                      <IconPhoto size={14} />
                      <span>Enviar Capa</span>
                    </Button>
                    <div className="flex-1">
                      <ClearableInput
                        value={loginBgUrl.startsWith("data:") ? "" : loginBgUrl}
                        onChange={(e) => setLoginBgUrl(e.target.value)}
                        onClear={() => setLoginBgUrl("")}
                        placeholder={
                          loginBgUrl.startsWith("data:")
                            ? "Imagem de capa enviada por arquivo"
                            : "URL da imagem de fundo (https://...)"
                        }
                      />
                    </div>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1">
                  <div className="flex items-center justify-between rounded-lg border border-border bg-muted/20 px-3 py-2.5">
                    <span className="text-xs text-muted-foreground">
                      Exibir "Registre-se" no login
                    </span>
                    <Switch
                      checked={allowPublicRegister}
                      onCheckedChange={setAllowPublicRegister}
                    />
                  </div>
                  <div className="flex items-center justify-between rounded-lg border border-border bg-muted/20 px-3 py-2.5">
                    <span className="text-xs text-muted-foreground">
                      Exibir link do Manual no login
                    </span>
                    <Switch checked={showDocsLink} onCheckedChange={setShowDocsLink} />
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>

          <div className="lg:col-span-5">
            <Card className="border-border sticky top-20">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm">Pré-visualização do Login</CardTitle>
                <CardDescription className="text-xs">
                  Simulação em tempo real da tela <code>/login</code>.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <div className="overflow-hidden rounded-xl border border-border shadow-md grid grid-cols-12 min-h-[340px]">
                  <div
                    className="col-span-5 relative flex flex-col justify-between p-4 text-white overflow-hidden"
                    style={{
                      backgroundColor: primaryColor,
                      backgroundImage: loginBgUrl
                        ? `linear-gradient(135deg, rgba(15,23,42,0.82), rgba(15,23,42,0.68)), url(${loginBgUrl})`
                        : `linear-gradient(145deg, ${primaryColor}, #0f172a)`,
                      backgroundSize: "cover",
                      backgroundPosition: "center",
                    }}
                  >
                    <div className="flex items-center gap-2">
                      {previewLogoUrl ? (
                        <div className="h-8 w-8 rounded-lg bg-white/95 p-1 flex items-center justify-center shrink-0 shadow-xs">
                          <img
                            src={previewLogoUrl}
                            alt="Logo"
                            className="h-full w-full object-contain"
                          />
                        </div>
                      ) : (
                        <div className="h-8 w-8 rounded-lg bg-white/20 flex items-center justify-center font-bold text-xs shrink-0">
                          {previewTradeName.slice(0, 2).toUpperCase()}
                        </div>
                      )}
                      <div className="min-w-0">
                        <div className="text-xs font-bold truncate leading-tight">
                          {previewTradeName}
                        </div>
                        <div className="text-[10px] text-white/75 truncate">
                          {previewLegalName}
                        </div>
                      </div>
                    </div>

                    <div className="space-y-1.5 my-4">
                      <div className="text-xs font-bold leading-snug">
                        {loginHeadline || "Gestão Integrada de Operações"}
                      </div>
                      <div className="text-[10px] text-white/80 leading-relaxed line-clamp-3">
                        {loginSubtitle || "Acesse sua conta corporativa."}
                      </div>
                    </div>

                    <div className="text-[9px] text-white/70 truncate">
                      {tenantProfile?.cnpj
                        ? `CNPJ ${tenantProfile.cnpj}`
                        : tenantProfile?.website_url || tenantProfile?.support_email || ""}
                    </div>
                  </div>

                  <div className="col-span-7 bg-card p-4 flex flex-col justify-center space-y-3">
                    <div>
                      <div className="text-xs font-bold text-foreground">
                        Acessar {previewTradeName}
                      </div>
                      <div className="text-[10px] text-muted-foreground">
                        Informe suas credenciais corporativas
                      </div>
                    </div>
                    <div className="space-y-2">
                      <div className="h-6 rounded border border-border bg-muted/30 px-2 flex items-center text-[10px] text-muted-foreground">
                        usuario@empresa.com
                      </div>
                      <div className="h-6 rounded border border-border bg-muted/30 px-2 flex items-center text-[10px] text-muted-foreground">
                        ••••••••
                      </div>
                      <div
                        className="h-6 rounded text-white text-[10px] font-semibold flex items-center justify-center"
                        style={{ backgroundColor: primaryColor }}
                      >
                        Entrar
                      </div>
                    </div>
                    {(tenantProfile?.support_email || tenantProfile?.support_phone) && (
                      <div className="pt-2 border-t border-border text-[9px] text-muted-foreground truncate">
                        Suporte:{" "}
                        {tenantProfile?.support_email || tenantProfile?.support_phone}
                      </div>
                    )}
                  </div>
                </div>
              </CardContent>
            </Card>
          </div>
        </form>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Aparência"
        subtitle="Personalização global de cores, bordas, fontes e estilo."
      />

      {savedSuccess && (
        <div className="bg-green-500/10 border border-green-500/30 text-green-700 dark:text-green-300 p-3 rounded-lg text-xs flex items-center gap-2">
          <IconCheck size={16} className="text-green-500" />
          <span>
            Configurações visuais salvas e propagadas dinamicamente para os Design Tokens do tenant!
          </span>
        </div>
      )}

      {/* Barra Compacta de Motores & Temas */}
      <div className="bg-card border border-border rounded-lg p-3 px-4 shadow-2xs space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center space-x-3">
            <div className="p-2 rounded-md bg-primary/10 text-primary">
              <IconCpu size={16} />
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
                <code>{currentEngine?.slug || selectedSlug}</code> • v
                {currentEngine?.version || "1.0.0"} •{" "}
                {currentEngine?.description ||
                  "Motor oficial padrão em React 18, Vite e Tailwind CSS"}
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
              <IconChevronUp size={14} />
            ) : (
              <IconChevronDown size={14} />
            )}
          </Button>
        </div>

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
                        {isSelected && <IconCheck size={14} className="text-primary" />}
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
          <CardTitle className="text-lg">Tema & Cores do Sistema</CardTitle>
          <CardDescription className="text-xs">
            Ajuste a cor primária, o arredondamento dos cantos e a escala de fonte. Os Design Tokens (<code>--sf-*</code>) são atualizados em tempo real.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSaveTheme} className="space-y-6">
            <div className="space-y-3">
              <label className="text-xs font-normal text-muted-foreground block">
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
                      <IconCheck size={12} className="ml-1" />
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

            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <label className="text-xs font-normal text-muted-foreground flex items-center gap-1.5">
                  <IconSquare size={16} />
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
            </div>

            <div className="space-y-3">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <label className="text-xs font-normal text-muted-foreground flex items-center gap-1.5">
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

                <div className="flex flex-col items-center gap-1 pl-3 border-l border-border/60">
                  <div className="w-10 h-10 rounded-md bg-primary/20 border-2 border-primary flex items-center justify-center transition-all duration-150">
                    <span
                      className="font-bold text-primary leading-none select-none transition-all duration-150"
                      style={{ fontSize: `${Math.round(14 * (fontScalePct / 100))}px` }}
                    >
                      Aa
                    </span>
                  </div>
                  <span className="text-[10px] font-mono text-muted-foreground">
                    {fontScalePct}%
                  </span>
                </div>
              </div>
              <p className="text-[11px] text-muted-foreground">
                Define a escala padrão do workspace. Cada usuário também pode ajustar sua própria escala em{" "}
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
                    (sua sessão usa override de <code>{user.preferred_font_scale}</code>).
                  </span>
                ) : (
                  "."
                )}
              </p>
            </div>

            <div className="space-y-2">
              <label className="text-xs font-normal text-muted-foreground flex items-center gap-1.5">
                <IconCode size={16} />
                CSS Personalizado Injetado
              </label>
              <textarea
                rows={3}
                placeholder="/* Regras CSS específicas para este workspace */"
                value={customCss}
                onChange={(e) => setCustomCss(e.target.value)}
                className="w-full bg-background border rounded-md p-3 font-mono text-xs focus:ring-1 focus:ring-primary focus:outline-none"
              />
            </div>

            <Button type="submit" disabled={isSaving} className="gap-2">
              {isSaving ? "Salvando..." : "Salvar Tema & Cores"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
};
