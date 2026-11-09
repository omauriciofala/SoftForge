import React, { useEffect, useState } from "react";
import {
  IconBuilding,
  IconEye,
  IconEyeOff,
  IconLock,
  IconMail,
  IconPhone,
  IconUser,
  IconWorld,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { updateDocumentTitle, useRouter } from "@/core/router";
import { useAuth, type User } from "./AuthContext";

const REGISTER_SLUGS = new Set(["registro", "register", "criar-conta"]);

export interface PublicBranding {
  workspace_id?: string | null;
  trade_name: string;
  legal_name: string;
  cnpj?: string | null;
  logo_url?: string | null;
  primary_color: string;
  border_radius: string;
  login_headline: string;
  login_subtitle: string;
  login_bg_url?: string | null;
  support_email?: string | null;
  support_phone?: string | null;
  website_url?: string | null;
  allow_public_register: boolean;
  show_docs_link: boolean;
}

const DEFAULT_BRANDING: PublicBranding = {
  trade_name: "Rede Pronta",
  legal_name: "Rede Pronta",
  cnpj: null,
  logo_url: null,
  primary_color: "#2563eb",
  border_radius: "8px",
  login_headline: "Gestão Integrada de Operações, Suprimentos e Finanças",
  login_subtitle:
    "Acesse sua conta corporativa para gerenciar processos, equipes e indicadores.",
  login_bg_url: null,
  support_email: null,
  support_phone: null,
  website_url: null,
  allow_public_register: false,
  show_docs_link: false,
};

export interface AuthFormsProps {
  onOpenDocs?: () => void;
}

export const AuthForms: React.FC<AuthFormsProps> = ({ onOpenDocs }) => {
  const { login } = useAuth();
  const { segments, navigate } = useRouter();
  const isRegisterRoute = REGISTER_SLUGS.has(segments[0] || "");
  const [isRegister, setIsRegister] = useState(isRegisterRoute);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [fullName, setFullName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [branding, setBranding] = useState<PublicBranding>(DEFAULT_BRANDING);

  useEffect(() => {
    setIsRegister(isRegisterRoute);
  }, [isRegisterRoute]);

  useEffect(() => {
    let active = true;
    if (typeof window !== "undefined" && typeof window.fetch === "function") {
      window
        .fetch("/api/v1/system/public-branding", {
          headers: { Accept: "application/json" },
        })
        .then((res) => (res.ok ? res.json() : null))
        .then((data) => {
          if (active && data && typeof data === "object" && data.trade_name) {
            setBranding((prev) => ({ ...prev, ...data }));
          }
        })
        .catch(() => {
          // fallback silencioso para DEFAULT_BRANDING
        });
    }
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    updateDocumentTitle(
      isRegister ? "Criar Conta" : "Entrar",
      branding.trade_name || "Rede Pronta"
    );
  }, [isRegister, branding.trade_name]);

  const toggleMode = () => {
    const nextRegister = !isRegister;
    setIsRegister(nextRegister);
    setError(null);
    navigate(nextRegister ? "/registro" : "/login");
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);

    try {
      localStorage.removeItem("softforge_access_token");

      if (isRegister) {
        await AXIOS_INSTANCE.post("/api/v1/auth/register", {
          email,
          password,
          full_name: fullName,
        });
      }

      const loginRes = await AXIOS_INSTANCE.post<{
        access_token: string;
        refresh_token?: string;
      }>("/api/v1/auth/login", {
        email,
        password,
      });

      const token = loginRes.data.access_token;
      localStorage.setItem("softforge_access_token", token);
      if (loginRes.data.refresh_token) {
        localStorage.setItem(
          "softforge_refresh_token",
          loginRes.data.refresh_token
        );
      }

      const meRes = await AXIOS_INSTANCE.get<User>("/api/v1/auth/me", {
        headers: { Authorization: `Bearer ${token}` },
      });

      login(token, meRes.data);
    } catch (err: any) {
      localStorage.removeItem("softforge_access_token");
      const msg = err.response?.data?.message || "Ocorreu um erro na autenticação.";
      setError(msg);
    } finally {
      setLoading(false);
    }
  };

  const primaryColor = branding.primary_color || "#2563eb";
  const initials = (branding.trade_name || "RP")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join("");

  return (
    <div className="min-h-screen w-full grid grid-cols-1 lg:grid-cols-12 bg-background">
      {/* Painel Institucional Esquerdo (Split-Screen) */}
      <div
        className="hidden lg:flex lg:col-span-5 xl:col-span-6 relative flex-col justify-between p-10 xl:p-14 text-white overflow-hidden"
        style={{
          backgroundColor: primaryColor,
          backgroundImage: branding.login_bg_url
            ? `linear-gradient(145deg, rgba(15,23,42,0.86), rgba(15,23,42,0.72)), url(${branding.login_bg_url})`
            : `linear-gradient(145deg, ${primaryColor}, #0f172a)`,
          backgroundSize: "cover",
          backgroundPosition: "center",
        }}
      >
        {/* Identidade no Topo */}
        <div className="relative z-10 flex items-center gap-3.5">
          {branding.logo_url ? (
            <div className="h-12 w-12 rounded-xl bg-white/95 p-1.5 flex items-center justify-center shadow-md shrink-0">
              <img
                src={branding.logo_url}
                alt={branding.trade_name}
                className="h-full w-full object-contain"
              />
            </div>
          ) : (
            <div className="h-12 w-12 rounded-xl bg-white/15 border border-white/25 flex items-center justify-center font-bold text-base shadow-sm shrink-0">
              {initials || <IconBuilding size={22} />}
            </div>
          )}
          <div className="min-w-0">
            <div className="text-lg font-bold tracking-tight truncate">
              {branding.trade_name}
            </div>
            {branding.legal_name && branding.legal_name !== branding.trade_name && (
              <div className="text-xs text-white/75 truncate">{branding.legal_name}</div>
            )}
          </div>
        </div>

        {/* Chamada Central */}
        <div className="relative z-10 max-w-lg space-y-4 my-auto py-12">
          <h1 className="text-2xl xl:text-3xl font-bold tracking-tight leading-snug">
            {branding.login_headline}
          </h1>
          <p className="text-sm text-white/80 leading-relaxed">
            {branding.login_subtitle}
          </p>
        </div>

        {/* Rodapé Institucional */}
        <div className="relative z-10 flex flex-wrap items-center justify-between gap-4 border-t border-white/15 pt-4 text-xs text-white/70">
          <div className="truncate">
            {branding.legal_name || branding.trade_name}
            {branding.cnpj ? ` • CNPJ ${branding.cnpj}` : ""}
          </div>
          <div className="flex items-center gap-4">
            {branding.website_url && (
              <a
                href={branding.website_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 hover:text-white transition-colors"
              >
                <IconWorld size={13} />
                <span>Site</span>
              </a>
            )}
            {branding.support_phone && (
              <span className="inline-flex items-center gap-1">
                <IconPhone size={13} />
                <span>{branding.support_phone}</span>
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Painel Direito: Formulário de Autenticação */}
      <div className="col-span-1 lg:col-span-7 xl:col-span-6 flex flex-col justify-center items-center p-6 sm:p-12">
        <div className="w-full max-w-sm space-y-6">
          {/* Cabeçalho da Empresa (Visível no mobile e reforçado no topo do form) */}
          <div className="space-y-2 text-center lg:text-left">
            <div className="inline-flex lg:hidden items-center justify-center gap-2.5 mb-2">
              {branding.logo_url ? (
                <div className="h-10 w-10 rounded-lg border border-border bg-card p-1 flex items-center justify-center shadow-2xs">
                  <img
                    src={branding.logo_url}
                    alt={branding.trade_name}
                    className="h-full w-full object-contain"
                  />
                </div>
              ) : (
                <div
                  className="h-10 w-10 rounded-lg text-white flex items-center justify-center font-bold text-sm shadow-2xs"
                  style={{ backgroundColor: primaryColor }}
                >
                  {initials}
                </div>
              )}
              <div className="text-left">
                <div className="text-sm font-bold text-foreground leading-tight">
                  {branding.trade_name}
                </div>
                {branding.legal_name && branding.legal_name !== branding.trade_name && (
                  <div className="text-[11px] text-muted-foreground">
                    {branding.legal_name}
                  </div>
                )}
              </div>
            </div>

            <h2 className="text-xl font-bold tracking-tight text-foreground">
              {isRegister
                ? `Criar conta em ${branding.trade_name}`
                : `Acessar ${branding.trade_name}`}
            </h2>
            <p className="text-xs text-muted-foreground">
              {isRegister
                ? "Preencha seus dados para criar sua conta."
                : "Informe suas credenciais corporativas para continuar."}
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {error && (
              <div className="rounded-lg bg-destructive/10 p-3 text-xs text-destructive font-medium border border-destructive/25">
                {error}
              </div>
            )}

            {isRegister && (
              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground block">
                  Nome Completo
                </label>
                <div className="relative">
                  <IconUser
                    size={15}
                    className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground"
                  />
                  <Input
                    type="text"
                    placeholder="Seu nome completo"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="pl-9"
                    required
                  />
                </div>
              </div>
            )}

            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground block">
                E-mail
              </label>
              <div className="relative">
                <IconMail
                  size={15}
                  className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground"
                />
                <Input
                  type="email"
                  placeholder="dev@softforge.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="pl-9"
                  required
                />
              </div>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground block">
                Senha
              </label>
              <div className="relative">
                <IconLock
                  size={15}
                  className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground"
                />
                <Input
                  type={showPassword ? "text" : "password"}
                  placeholder="Mínimo 8 caracteres"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="pl-9 pr-9"
                  required
                  minLength={8}
                />
                <button
                  type="button"
                  tabIndex={-1}
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Ocultar senha" : "Mostrar senha"}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground transition-colors"
                >
                  {showPassword ? <IconEyeOff size={15} /> : <IconEye size={15} />}
                </button>
              </div>
            </div>

            <Button
              type="submit"
              className="w-full"
              disabled={loading}
              style={{ backgroundColor: primaryColor }}
            >
              {loading
                ? "Entrando..."
                : isRegister
                  ? "Registrar e Entrar"
                  : "Entrar na Plataforma"}
            </Button>

            {(branding.allow_public_register || isRegister || branding.show_docs_link) && (
              <div className="text-center pt-2 space-y-2">
                {(branding.allow_public_register || isRegister) && (
                  <button
                    type="button"
                    className="text-xs text-primary hover:underline block w-full"
                    onClick={toggleMode}
                  >
                    {isRegister
                      ? "Já possui uma conta? Faça login"
                      : "Não possui uma conta? Registre-se"}
                  </button>
                )}

                {branding.show_docs_link && onOpenDocs && (
                  <button
                    type="button"
                    className="text-xs text-muted-foreground hover:text-foreground inline-flex items-center gap-1 pt-2 border-t border-border w-full justify-center"
                    onClick={onOpenDocs}
                  >
                    <span>Acessar Manual Técnico</span>
                  </button>
                )}
              </div>
            )}
          </form>

          {(branding.support_email || branding.support_phone) && (
            <div className="pt-4 border-t border-border text-center text-[11px] text-muted-foreground">
              Suporte:{" "}
              {branding.support_email && (
                <a
                  href={`mailto:${branding.support_email}`}
                  className="text-foreground hover:underline font-medium"
                >
                  {branding.support_email}
                </a>
              )}
              {branding.support_email && branding.support_phone ? " • " : ""}
              {branding.support_phone && <span>{branding.support_phone}</span>}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
