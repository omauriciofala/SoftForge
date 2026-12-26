import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  IconBuilding,
  IconCheck,
  IconLock,
  IconRefresh,
  IconTrash,
  IconUpload,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { MaskedInput } from "@/components/ui/masked-input";
import { useTheme, writeCachedPublicBranding } from "@/core/theme";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { sanitizeSafeImageSrc } from "@/lib/url-safety";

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

export interface ProfileCompanySectionProps {
  readOnly?: boolean;
}

export const ProfileCompanySection: React.FC<ProfileCompanySectionProps> = ({
  readOnly = false,
}) => {
  const { activeWorkspace, refreshWorkspaces } = useWorkspaces();
  const { refreshTheme } = useTheme();

  const logoInputRef = useRef<HTMLInputElement>(null);

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [savedOk, setSavedOk] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [fullProfile, setFullProfile] = useState<TenantProfileData | null>(null);
  const [workspaceSlug, setWorkspaceSlug] = useState("");
  const [tradeName, setTradeName] = useState("");
  const [legalName, setLegalName] = useState("");
  const [cnpj, setCnpj] = useState("");
  const [logoUrl, setLogoUrl] = useState("");
  const [supportEmail, setSupportEmail] = useState("");
  const [supportPhone, setSupportPhone] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");

  const loadProfile = useCallback(async () => {
    if (!activeWorkspace?.id) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await AXIOS_INSTANCE.get<TenantProfileData>(
        `/api/v1/workspaces/${activeWorkspace.id}/tenant-profile`
      );
      const d = res.data;
      setFullProfile(d);
      setWorkspaceSlug(activeWorkspace.slug || "");
      setTradeName(d.trade_name || activeWorkspace.name || "");
      setLegalName(d.legal_name || d.trade_name || activeWorkspace.name || "");
      setCnpj(d.cnpj || "");
      setLogoUrl(d.logo_url || "");
      setSupportEmail(d.support_email || "");
      setSupportPhone(d.support_phone || "");
      setWebsiteUrl(d.website_url || "");
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.message || "Erro ao carregar dados da empresa.");
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace?.id, activeWorkspace?.name, activeWorkspace?.slug]);

  useEffect(() => {
    loadProfile();
  }, [loadProfile]);

  const handleImageFile = (
    file: File | undefined,
    onLoaded: (dataUri: string) => void
  ) => {
    if (readOnly || !file) return;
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
    if (readOnly || !activeWorkspace?.id) return;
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
          fullProfile?.login_headline ||
          "Gestão Integrada de Operações, Suprimentos e Finanças",
        login_subtitle:
          fullProfile?.login_subtitle ||
          "Acesse sua conta corporativa para gerenciar processos, equipes e indicadores.",
        login_bg_url: fullProfile?.login_bg_url || null,
        support_email: supportEmail.trim() || null,
        support_phone: supportPhone.trim() || null,
        website_url: websiteUrl.trim() || null,
        allow_public_register: Boolean(fullProfile?.allow_public_register),
        show_docs_link: Boolean(fullProfile?.show_docs_link),
      };

      const cleanSlug = workspaceSlug
        .trim()
        .toLowerCase()
        .replace(/[^a-z0-9-]/g, "-")
        .replace(/-+/g, "-")
        .replace(/^-|-$/g, "");
      if (cleanSlug && cleanSlug.length >= 2 && cleanSlug !== activeWorkspace.slug) {
        await AXIOS_INSTANCE.patch(`/api/v1/workspaces/${activeWorkspace.id}`, {
          slug: cleanSlug,
        });
      }

      const res = await AXIOS_INSTANCE.put<TenantProfileData>(
        `/api/v1/workspaces/${activeWorkspace.id}/tenant-profile`,
        payload
      );
      setFullProfile(res.data);
      writeCachedPublicBranding({
        trade_name: res.data.trade_name,
        legal_name: res.data.legal_name,
        cnpj: res.data.cnpj,
        logo_url: res.data.logo_url,
        support_email: res.data.support_email,
        support_phone: res.data.support_phone,
        website_url: res.data.website_url,
      });
      await Promise.all([refreshTheme(), refreshWorkspaces()]);
      setSavedOk(true);
      setTimeout(() => setSavedOk(false), 3000);
    } catch (err: any) {
      setErrorMsg(err?.response?.data?.message || "Não foi possível salvar as alterações.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card id="empresa" className="border-border">
      <CardHeader className="pb-3">
        <CardTitle className="text-base font-bold flex items-center gap-2">
          <IconBuilding size={18} className="text-primary" />
          <span>Empresa</span>
        </CardTitle>
        <CardDescription className="text-xs">
          Dados institucionais, logotipo e canais de suporte do Tenant exibidos no sistema e na tela de login.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSave} className="space-y-4">
          {readOnly && (
            <div
              role="status"
              className="flex items-center gap-2 rounded-lg border border-border bg-muted/40 px-4 py-2.5 text-xs text-muted-foreground"
            >
              <IconLock size={15} className="shrink-0 text-muted-foreground" />
              <span>
                Modo somente leitura. A edição dos dados da empresa é restrita a administradores e proprietários do workspace.
              </span>
            </div>
          )}

          {savedOk && (
            <div className="flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs font-medium text-emerald-700 dark:text-emerald-300">
              <IconCheck size={15} />
              <span>Dados institucionais da empresa atualizados.</span>
            </div>
          )}

          {errorMsg && (
            <div className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs font-medium text-destructive">
              {errorMsg}
            </div>
          )}

          <div className="flex flex-col sm:flex-row items-start sm:items-center gap-4 rounded-lg border border-border bg-muted/20 p-3.5">
            <div className="flex h-16 w-16 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-border bg-background shadow-2xs">
              {(() => {
                const safeLogoSrc = sanitizeSafeImageSrc(logoUrl);
                return safeLogoSrc ? (
                  <img
                    src={safeLogoSrc}
                    alt="Logo da Empresa"
                    className="h-full w-full object-contain p-1.5"
                  />
                ) : (
                  <IconBuilding size={26} className="text-muted-foreground/60" />
                );
              })()}
            </div>
            <div className="flex-1 space-y-2 w-full">
              {!readOnly && (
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
              )}
              <ClearableInput
                id="company-logo-url"
                value={logoUrl.startsWith("data:") ? "" : logoUrl}
                onChange={(e) => setLogoUrl(e.target.value)}
                onClear={() => setLogoUrl("")}
                disabled={readOnly}
                placeholder={
                  logoUrl.startsWith("data:")
                    ? "Imagem enviada por arquivo (ou cole uma URL para substituir)"
                    : "Ou informe a URL da logo (https://...)"
                }
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label
                htmlFor="company-trade-name"
                className="text-xs font-normal text-muted-foreground block mb-1"
              >
                Nome Fantasia / Exibição *
              </label>
              <ClearableInput
                id="company-trade-name"
                value={tradeName}
                onChange={(e) => setTradeName(e.target.value)}
                onClear={() => setTradeName("")}
                disabled={readOnly}
                placeholder="Ex.: Rede Pronta"
                required
              />
            </div>
            <div>
              <label
                htmlFor="company-workspace-slug"
                className="text-xs font-normal text-muted-foreground block mb-1"
              >
                Slug Curto (`/ws/&lt;slug&gt;/`)
              </label>
              <ClearableInput
                id="company-workspace-slug"
                value={workspaceSlug}
                onChange={(e) =>
                  setWorkspaceSlug(
                    e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "")
                  )
                }
                onClear={() => setWorkspaceSlug("")}
                disabled={readOnly}
                placeholder="Ex.: rdp"
              />
            </div>
            <div>
              <label
                htmlFor="company-cnpj"
                className="text-xs font-normal text-muted-foreground block mb-1"
              >
                CNPJ
              </label>
              <MaskedInput
                id="company-cnpj"
                mask="cpf_cnpj"
                value={cnpj}
                onChange={(e) => setCnpj(e.target.value)}
                disabled={readOnly}
                placeholder="00.000.000/0000-00"
              />
            </div>
          </div>

          <div>
            <label
              htmlFor="company-legal-name"
              className="text-xs font-normal text-muted-foreground block mb-1"
            >
              Nome Institucional / Razão Social *
            </label>
            <ClearableInput
              id="company-legal-name"
              value={legalName}
              onChange={(e) => setLegalName(e.target.value)}
              onClear={() => setLegalName("")}
              disabled={readOnly}
              placeholder="Ex.: Rede Pronta Soluções em Telecomunicações Ltda."
              required
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label
                htmlFor="company-support-email"
                className="text-xs font-normal text-muted-foreground block mb-1"
              >
                E-mail de Suporte
              </label>
              <ClearableInput
                id="company-support-email"
                type="email"
                value={supportEmail}
                onChange={(e) => setSupportEmail(e.target.value)}
                onClear={() => setSupportEmail("")}
                disabled={readOnly}
                placeholder="suporte@empresa.com"
              />
            </div>
            <div>
              <label
                htmlFor="company-support-phone"
                className="text-xs font-normal text-muted-foreground block mb-1"
              >
                Telefone / WhatsApp
              </label>
              <MaskedInput
                id="company-support-phone"
                mask="phone"
                value={supportPhone}
                onChange={(e) => setSupportPhone(e.target.value)}
                disabled={readOnly}
                placeholder="(00) 00000-0000"
              />
            </div>
            <div>
              <label
                htmlFor="company-website-url"
                className="text-xs font-normal text-muted-foreground block mb-1"
              >
                Site Institucional
              </label>
              <ClearableInput
                id="company-website-url"
                value={websiteUrl}
                onChange={(e) => setWebsiteUrl(e.target.value)}
                onClear={() => setWebsiteUrl("")}
                disabled={readOnly}
                placeholder="https://redepronta.com"
              />
            </div>
          </div>

          <div className="flex items-center justify-end gap-2 pt-1">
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
            {!readOnly && (
              <Button type="submit" disabled={saving} className="gap-1.5">
                <IconCheck size={16} />
                <span>{saving ? "Salvando..." : "Salvar"}</span>
              </Button>
            )}
          </div>
        </form>
      </CardContent>
    </Card>
  );
};

export default ProfileCompanySection;
