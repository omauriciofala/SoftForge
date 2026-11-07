import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  IconBuilding,
  IconCheck,
  IconDeviceFloppy,
  IconLogin,
  IconPhoto,
  IconRefresh,
  IconTrash,
  IconUpload,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useTheme } from "@/core/theme";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { MaskedInput } from "@/components/ui/masked-input";
import { PageHeader } from "@/components/ui/page-header";
import { Switch } from "@/components/ui/switch";

export const FEATURE_META = {
  id: "tenant_branding",
  appId: "core",
  slug: "empresa",
  aliases: ["tenant", "identidade", "personalizacao"],
  label: "Empresa",
  icon: IconBuilding,
  category: "core" as const,
  order: 105,
  showInSidebar: true,
};

export interface TenantProfileData {
  trade_name: string;
  legal_name: string;
  cnpj: string | null;
  logo_url: string | null;
  login_headline: string;
  login_subtitle: string;
  login_bg_url: string | null;
  support_email: string | null;
  support_phone: string | null;
  website_url: string | null;
  allow_public_register: boolean;
  show_docs_link: boolean;
}

export function TenantBrandingView() {
  const { activeWorkspace, refreshWorkspaces } = useWorkspaces();
  const { activeTheme, refreshTheme } = useTheme();

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedOk, setSavedOk] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [tradeName, setTradeName] = useState("");
  const [legalName, setLegalName] = useState("");
  const [cnpj, setCnpj] = useState("");
  const [logoUrl, setLogoUrl] = useState("");
  const [loginHeadline, setLoginHeadline] = useState(
    "Gestão Integrada de Operações, Suprimentos e Finanças"
  );
  const [loginSubtitle, setLoginSubtitle] = useState(
    "Acesse sua conta corporativa para gerenciar processos, equipes e indicadores."
  );
  const [loginBgUrl, setLoginBgUrl] = useState("");
  const [supportEmail, setSupportEmail] = useState("");
  const [supportPhone, setSupportPhone] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [allowPublicRegister, setAllowPublicRegister] = useState(false);
  const [showDocsLink, setShowDocsLink] = useState(false);

  const logoInputRef = useRef<HTMLInputElement>(null);
  const bgInputRef = useRef<HTMLInputElement>(null);

  const loadProfile = useCallback(async () => {
    if (!activeWorkspace?.id) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.get<TenantProfileData>(
        `/api/v1/workspaces/${activeWorkspace.id}/tenant-profile`
      );
      const d = res.data;
      setTradeName(d.trade_name || activeWorkspace.name || "");
      setLegalName(d.legal_name || d.trade_name || activeWorkspace.name || "");
      setCnpj(d.cnpj || "");
      setLogoUrl(d.logo_url || "");
      setLoginHeadline(
        d.login_headline || "Gestão Integrada de Operações, Suprimentos e Finanças"
      );
      setLoginSubtitle(
        d.login_subtitle ||
          "Acesse sua conta corporativa para gerenciar processos, equipes e indicadores."
      );
      setLoginBgUrl(d.login_bg_url || "");
      setSupportEmail(d.support_email || "");
      setSupportPhone(d.support_phone || "");
      setWebsiteUrl(d.website_url || "");
      setAllowPublicRegister(Boolean(d.allow_public_register));
      setShowDocsLink(Boolean(d.show_docs_link));
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.message || "Erro ao carregar dados da empresa.");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace?.id, activeWorkspace?.name]);

  useEffect(() => {
    loadProfile();
  }, [loadProfile]);

  const handleImageFile = (
    file: File | undefined,
    onLoaded: (dataUri: string) => void
  ) => {
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) {
      setErrorMsg("A imagem deve ter no máximo 2 MB.");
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

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace?.id) return;
    setSaving(true);
    setSavedOk(false);
    setErrorMsg(null);
    try {
      const payload: TenantProfileData = {
        trade_name: tradeName.trim() || activeWorkspace.name,
        legal_name: legalName.trim() || tradeName.trim() || activeWorkspace.name,
        cnpj: cnpj.trim() || null,
        logo_url: logoUrl.trim() || null,
        login_headline:
          loginHeadline.trim() || "Gestão Integrada de Operações, Suprimentos e Finanças",
        login_subtitle:
          loginSubtitle.trim() ||
          "Acesse sua conta corporativa para gerenciar processos, equipes e indicadores.",
        login_bg_url: loginBgUrl.trim() || null,
        support_email: supportEmail.trim() || null,
        support_phone: supportPhone.trim() || null,
        website_url: websiteUrl.trim() || null,
        allow_public_register: allowPublicRegister,
        show_docs_link: showDocsLink,
      };

      await AXIOS_INSTANCE.put(
        `/api/v1/workspaces/${activeWorkspace.id}/tenant-profile`,
        payload
      );
      await Promise.all([refreshTheme(), refreshWorkspaces()]);
      setSavedOk(true);
      setTimeout(() => setSavedOk(false), 3000);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.message || "Não foi possível salvar as alterações.");
    } finally {
      setSaving(false);
    }
  };

  const primaryColor =
    activeTheme?.custom_primary_color ||
    activeTheme?.css_variables?.["--sf-color-primary"] ||
    "#2563eb";

  return (
    <div className="space-y-6">
      <PageHeader
        title="Empresa"
        subtitle="Identidade institucional, logo e tela de login."
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={loadProfile}
              disabled={loading}
            >
              <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
              <span>Atualizar</span>
            </Button>
            <Button type="button" size="sm" onClick={handleSave} disabled={saving}>
              <IconDeviceFloppy size={15} />
              <span>{saving ? "Salvando..." : "Salvar"}</span>
            </Button>
          </div>
        }
      />

      {savedOk && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
          <IconCheck size={15} />
          <span>Dados da empresa e tela de login atualizados.</span>
        </div>
      )}

      {errorMsg && (
        <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs font-medium text-destructive">
          {errorMsg}
        </div>
      )}

      <form onSubmit={handleSave} className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 space-y-6">
          {/* Card 1: Identidade Institucional */}
          <Card className="border-border">
            <CardHeader className="pb-3">
              <CardTitle className="text-sm flex items-center gap-2">
                <IconBuilding size={16} className="text-primary" />
                <span>Identidade Institucional</span>
              </CardTitle>
              <CardDescription className="text-xs">
                Nome institucional, CNPJ e logotipo exibidos no topo do sistema e no login.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex flex-col sm:flex-row items-start sm:items-center gap-4 rounded-lg border border-border bg-muted/20 p-3.5">
                <div className="flex h-16 w-16 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-border bg-background shadow-2xs">
                  {logoUrl ? (
                    <img
                      src={logoUrl}
                      alt="Logo da Empresa"
                      className="h-full w-full object-contain p-1.5"
                    />
                  ) : (
                    <IconBuilding size={26} className="text-muted-foreground/60" />
                  )}
                </div>
                <div className="flex-1 space-y-2 w-full">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      ref={logoInputRef}
                      type="file"
                      accept="image/png,image/jpeg,image/webp,image/svg+xml"
                      className="hidden"
                      onChange={(e) => {
                        handleImageFile(e.target.files?.[0], setLogoUrl);
                        e.target.value = "";
                      }}
                    />
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => logoInputRef.current?.click()}
                    >
                      <IconUpload size={14} />
                      <span>Enviar Logo</span>
                    </Button>
                    {logoUrl && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => setLogoUrl("")}
                        className="text-destructive hover:text-destructive"
                      >
                        <IconTrash size={14} />
                        <span>Remover</span>
                      </Button>
                    )}
                  </div>
                  <ClearableInput
                    value={logoUrl.startsWith("data:") ? "" : logoUrl}
                    onChange={(e) => setLogoUrl(e.target.value)}
                    onClear={() => setLogoUrl("")}
                    placeholder={
                      logoUrl.startsWith("data:")
                        ? "Imagem enviada por arquivo (ou cole uma URL para substituir)"
                        : "Ou informe a URL da logo (https://...)"
                    }
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Nome Fantasia / Exibição *
                  </label>
                  <ClearableInput
                    value={tradeName}
                    onChange={(e) => setTradeName(e.target.value)}
                    onClear={() => setTradeName("")}
                    placeholder="Ex.: Rede Pronta"
                    required
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    CNPJ
                  </label>
                  <MaskedInput
                    mask="cpf_cnpj"
                    value={cnpj}
                    onChange={(e) => setCnpj(e.target.value)}
                    placeholder="00.000.000/0000-00"
                  />
                </div>
              </div>

              <div>
                <label className="text-xs font-normal text-muted-foreground block mb-1">
                  Nome Institucional / Razão Social *
                </label>
                <ClearableInput
                  value={legalName}
                  onChange={(e) => setLegalName(e.target.value)}
                  onClear={() => setLegalName("")}
                  placeholder="Ex.: Rede Pronta Soluções em Telecomunicações Ltda."
                  required
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    E-mail de Suporte
                  </label>
                  <ClearableInput
                    type="email"
                    value={supportEmail}
                    onChange={(e) => setSupportEmail(e.target.value)}
                    onClear={() => setSupportEmail("")}
                    placeholder="suporte@empresa.com"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Telefone / WhatsApp
                  </label>
                  <MaskedInput
                    mask="phone"
                    value={supportPhone}
                    onChange={(e) => setSupportPhone(e.target.value)}
                    placeholder="(00) 00000-0000"
                  />
                </div>
                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Site Institucional
                  </label>
                  <ClearableInput
                    value={websiteUrl}
                    onChange={(e) => setWebsiteUrl(e.target.value)}
                    onClear={() => setWebsiteUrl("")}
                    placeholder="https://redepronta.com"
                  />
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Card 2: Personalização da Tela de Login */}
          <Card className="border-border">
            <CardHeader className="pb-3">
              <CardTitle className="text-sm flex items-center gap-2">
                <IconLogin size={16} className="text-primary" />
                <span>Tela de Login</span>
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

        {/* Coluna Direita: Pré-visualização ao Vivo do Login Split-Screen */}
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
                {/* Painel Esquerdo */}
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
                    {logoUrl ? (
                      <div className="h-8 w-8 rounded-lg bg-white/95 p-1 flex items-center justify-center shrink-0 shadow-xs">
                        <img
                          src={logoUrl}
                          alt="Logo"
                          className="h-full w-full object-contain"
                        />
                      </div>
                    ) : (
                      <div className="h-8 w-8 rounded-lg bg-white/20 flex items-center justify-center font-bold text-xs shrink-0">
                        {(tradeName || "RP").slice(0, 2).toUpperCase()}
                      </div>
                    )}
                    <div className="min-w-0">
                      <div className="text-xs font-bold truncate leading-tight">
                        {tradeName || "Empresa"}
                      </div>
                      <div className="text-[10px] text-white/75 truncate">
                        {legalName || tradeName || "Nome Institucional"}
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
                    {cnpj ? `CNPJ ${cnpj}` : websiteUrl || supportEmail || ""}
                  </div>
                </div>

                {/* Painel Direito (Formulário) */}
                <div className="col-span-7 bg-card p-4 flex flex-col justify-center space-y-3">
                  <div>
                    <div className="text-xs font-bold text-foreground">
                      Acessar {tradeName || "Sistema"}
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
                  {(supportEmail || supportPhone) && (
                    <div className="pt-2 border-t border-border text-[9px] text-muted-foreground truncate">
                      Suporte: {supportEmail || supportPhone}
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

export default TenantBrandingView;
