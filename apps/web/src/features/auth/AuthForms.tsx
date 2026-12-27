import React, { useEffect, useState } from "react";
import {
  IconBolt,
  IconBuilding,
  IconCode,
  IconEye,
  IconEyeOff,
  IconLock,
  IconMail,
  IconMoon,
  IconPhone,
  IconSun,
  IconUser,
  IconWorld,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { updateDocumentFavicon, updateDocumentTitle, useRouter } from "@/core/router";
import {
  applyPrimaryColorToDom,
  readCachedPublicBranding,
  useColorMode,
  writeCachedPublicBranding,
} from "@/core/theme";
import { useAuth, type User } from "./AuthContext";
import { DevUserMenu, isDevStack, type DevRole } from "./DevUserMenu";

const REGISTER_SLUGS = new Set(["registro", "register", "criar-conta"]);

const OAUTH_LOGIN_ERROR_MESSAGES: Record<string, string> = {
  not_linked:
    "Esta conta Google ainda não está vinculada a um usuário. Entre com e-mail e senha e vincule em Minha Conta → Segurança.",
  cancelled: "Login com Google cancelado.",
  not_configured: "Login com Google não está configurado neste servidor.",
  unverified_email: "O e-mail da conta Google precisa estar verificado.",
  oauth_failed: "Não foi possível concluir a autenticação com o Google.",
};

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
  primary_color: "#334155",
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

const LoginBrandingSkeleton: React.FC = () => (
  <div
    data-testid="login-branding-skeleton"
    className="min-h-screen w-full grid grid-cols-1 lg:grid-cols-12 bg-background"
  >
    {/* Painel Esquerdo: Esqueleto Neutro em Tons de Cinza */}
    <div className="hidden lg:flex lg:col-span-5 xl:col-span-6 flex-col justify-between p-10 xl:p-14 bg-muted/60 border-r border-border">
      <div className="flex items-center gap-3.5 animate-pulse">
        <div className="h-12 w-12 rounded-xl bg-muted-foreground/20 shrink-0" />
        <div className="space-y-2">
          <div className="h-4 w-32 rounded bg-muted-foreground/20" />
          <div className="h-3 w-24 rounded bg-muted-foreground/15" />
        </div>
      </div>

      <div className="max-w-lg space-y-4 my-auto py-12 animate-pulse">
        <div className="h-7 w-4/5 rounded bg-muted-foreground/20" />
        <div className="h-7 w-3/5 rounded bg-muted-foreground/20" />
        <div className="h-4 w-full rounded bg-muted-foreground/15 pt-2" />
        <div className="h-4 w-2/3 rounded bg-muted-foreground/15" />
      </div>

      <div className="flex items-center justify-between border-t border-border pt-4 animate-pulse">
        <div className="h-3 w-40 rounded bg-muted-foreground/15" />
        <div className="h-3 w-20 rounded bg-muted-foreground/15" />
      </div>
    </div>

    {/* Painel Direito: Esqueleto Neutro do Formulário */}
    <div className="col-span-1 lg:col-span-7 xl:col-span-6 flex flex-col justify-center items-center p-6 sm:p-12">
      <div className="w-full max-w-sm space-y-6 animate-pulse">
        <div className="space-y-2">
          <div className="h-6 w-48 rounded bg-muted-foreground/20" />
          <div className="h-3.5 w-64 rounded bg-muted-foreground/15" />
        </div>
        <div className="space-y-4">
          <div className="space-y-1.5">
            <div className="h-3 w-16 rounded bg-muted-foreground/15" />
            <div className="h-9 w-full rounded-md bg-muted border border-border" />
          </div>
          <div className="space-y-1.5">
            <div className="h-3 w-16 rounded bg-muted-foreground/15" />
            <div className="h-9 w-full rounded-md bg-muted border border-border" />
          </div>
          <div className="h-9 w-full rounded-md bg-muted-foreground/25" />
        </div>
      </div>
    </div>
  </div>
);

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
  const [googleEnabled, setGoogleEnabled] = useState(false);
  const [googleLoading, setGoogleLoading] = useState(false);

  const [branding, setBranding] = useState<PublicBranding>(() => {
    const cached = readCachedPublicBranding();
    if (cached && cached.primary_color) {
      return {
        ...DEFAULT_BRANDING,
        ...cached,
      };
    }
    return DEFAULT_BRANDING;
  });

  const [isBrandingReady, setIsBrandingReady] = useState<boolean>(() => {
    const cached = readCachedPublicBranding();
    if (cached && cached.primary_color) {
      return true;
    }
    return !(typeof window !== "undefined" && typeof window.fetch === "function");
  });

  const { isDark, toggleLightDark } = useColorMode(branding.primary_color);

  useEffect(() => {
    setIsRegister(isRegisterRoute);
  }, [isRegisterRoute]);

  useEffect(() => {
    let active = true;
    const cached = readCachedPublicBranding();
    if (cached?.primary_color) {
      applyPrimaryColorToDom(cached.primary_color, cached.border_radius, cached.font_scale);
      updateDocumentFavicon(IconBolt, cached.primary_color);
    }

    if (typeof window !== "undefined" && typeof window.fetch === "function") {
      Promise.resolve(
        window.fetch("/api/v1/system/public-branding", {
          headers: { Accept: "application/json" },
        })
      )
        .then((res) => (res && res.ok ? res.json() : null))
        .then((data) => {
          if (!active) return;
          if (data && typeof data === "object" && data.trade_name) {
            const nextBranding: PublicBranding = {
              ...DEFAULT_BRANDING,
              ...data,
            };
            setBranding(nextBranding);
            writeCachedPublicBranding(nextBranding);
            updateDocumentFavicon(IconBolt, nextBranding.primary_color);
          }
          setIsBrandingReady(true);
        })
        .catch(() => {
          if (active) {
            setIsBrandingReady(true);
          }
        });
    } else {
      setIsBrandingReady(true);
    }
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (isBrandingReady && branding.primary_color) {
      applyPrimaryColorToDom(branding.primary_color, branding.border_radius);
      updateDocumentFavicon(IconBolt, branding.primary_color);
    }
  }, [isBrandingReady, branding.primary_color, branding.border_radius]);

  useEffect(() => {
    updateDocumentTitle(
      isRegister ? "Criar Conta" : "Entrar",
      branding.trade_name || "Rede Pronta"
    );
  }, [isRegister, branding.trade_name]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const oauthErr = params.get("oauth_error");
    if (oauthErr) {
      setError(
        OAUTH_LOGIN_ERROR_MESSAGES[oauthErr] ||
          "Não foi possível concluir a autenticação com o Google."
      );
    }
  }, []);

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    AXIOS_INSTANCE.get<{ google?: { enabled?: boolean } }>(
      "/api/v1/auth/oauth/providers",
      { signal: controller.signal }
    )
      .then((res) => {
        if (!active || !res?.data) return;
        const enabled = Boolean(res.data.google?.enabled);
        setGoogleEnabled(enabled);
      })
      .catch(() => {
        // Oculta botão Google se endpoint não responder ou se abortado
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, []);

  const handleGoogleLogin = async () => {
    setError(null);
    setGoogleLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<{ authorization_url: string }>(
        "/api/v1/auth/oauth/google/authorize",
        {
          params: {
            return_to: "/",
            error_return_to: "/login",
            response_mode: "redirect",
          },
        }
      );
      window.location.assign(res.data.authorization_url);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data
          ?.message || "Não foi possível iniciar o login com o Google.";
      setError(msg);
      setGoogleLoading(false);
    }
  };

  if (!isBrandingReady) {
    return <LoginBrandingSkeleton />;
  }

  const toggleMode = () => {
    const nextRegister = !isRegister;
    setIsRegister(nextRegister);
    setError(null);
    navigate(nextRegister ? "/registro" : "/login");
  };

  const authenticate = async (path: string, payload: Record<string, string>) => {
    const loginRes = await AXIOS_INSTANCE.post<{
      access_token: string;
      refresh_token?: string;
    }>(path, payload);

    const token = loginRes.data.access_token;
    localStorage.setItem("softforge_access_token", token);
    if (loginRes.data.refresh_token) {
      localStorage.setItem("softforge_refresh_token", loginRes.data.refresh_token);
    }

    const meRes = await AXIOS_INSTANCE.get<User>("/api/v1/auth/me", {
      headers: { Authorization: `Bearer ${token}` },
    });

    login(token, meRes.data);
  };

  const runAuth = async (action: () => Promise<void>) => {
    setError(null);
    setLoading(true);
    try {
      localStorage.removeItem("softforge_access_token");
      await action();
    } catch (err: any) {
      localStorage.removeItem("softforge_access_token");
      const msg = err.response?.data?.message || "Ocorreu um erro na autenticação.";
      setError(msg);
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    void runAuth(async () => {
      if (isRegister) {
        await AXIOS_INSTANCE.post("/api/v1/auth/register", {
          email,
          password,
          full_name: fullName,
        });
      }
      await authenticate("/api/v1/auth/login", { email, password });
    });
  };

  const handleDevLogin = (role: DevRole) =>
    void runAuth(() => authenticate("/api/v1/auth/dev/login", { role }));

  const primaryColor = branding.primary_color || "#334155";
  const initials = (branding.trade_name || "RP")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join("");

  return (
    <div className="min-h-dvh w-full grid grid-cols-1 lg:grid-cols-12 bg-background">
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
      <div className="col-span-1 lg:col-span-7 xl:col-span-6 flex flex-col lg:justify-center lg:items-center min-h-dvh lg:p-12 relative">
        {isDevStack() && (
          <div className="lg:absolute lg:inset-x-0 lg:top-0 h-16 flex shrink-0 items-center justify-center gap-1.5 border-b border-orange-300/80 bg-orange-100/95 text-xs font-medium text-orange-950">
            <IconCode size={14} />
            <span>Versão de Desenvolvimento</span>
          </div>
        )}
        {/* Topo enxuto App-First visível exclusivamente no mobile (< lg) */}
        <header
          data-testid="auth-mobile-header"
          className="lg:hidden pt-safe border-b border-border bg-card shrink-0"
          style={{ borderTop: `3px solid ${primaryColor}` }}
        >
          <div className="min-h-14 flex items-center justify-between gap-3 px-4 py-2">
          <div className="flex items-center gap-2.5 min-w-0">
            {branding.logo_url ? (
              <div className="h-9 w-9 rounded-lg border border-border bg-background p-1 flex items-center justify-center shrink-0">
                <img
                  src={branding.logo_url}
                  alt={branding.trade_name}
                  className="h-full w-full object-contain"
                />
              </div>
            ) : (
              <div
                className="h-9 w-9 rounded-lg text-white flex items-center justify-center font-bold text-xs shrink-0"
                style={{ backgroundColor: primaryColor }}
              >
                {initials}
              </div>
            )}
            <div className="min-w-0">
              <div className="text-sm font-bold text-foreground truncate">
                {branding.trade_name}
              </div>
              {branding.legal_name && branding.legal_name !== branding.trade_name && (
                <div className="text-[11px] text-muted-foreground truncate">
                  {branding.legal_name}
                </div>
              )}
            </div>
          </div>

          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={toggleLightDark}
            aria-label={isDark ? "Alternar para modo claro" : "Alternar para modo escuro"}
            title={isDark ? "Modo Claro" : "Modo Escuro"}
            className="h-11 w-11 p-0 shrink-0"
          >
            {isDark ? <IconSun size={18} /> : <IconMoon size={18} />}
          </Button>
          </div>
        </header>

        <div className="w-full max-w-sm mx-auto my-auto p-6 sm:p-8 lg:p-0 pb-safe space-y-6">
          <div className="flex items-start justify-between gap-3">
          <div className="space-y-1.5 text-left">
            <h2 className="text-xl font-bold tracking-tight text-foreground">
              {isRegister
                ? `Criar conta em ${branding.trade_name}`
                : `Acessar ${branding.trade_name}`}
            </h2>
            <p className="text-xs text-muted-foreground">
              {isRegister
                ? "Preencha seus dados para criar sua conta."
                : isDevStack()
                  ? "Entre com e-mail e senha ou escolha um usuário de teste no menu."
                  : "Informe suas credenciais corporativas para continuar."}
            </p>
          </div>
          {!isRegister && isDevStack() && <DevUserMenu onSelect={handleDevLogin} />}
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
                    autoComplete="name"
                    className="pl-9 h-11 md:h-9 text-base md:text-sm"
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
                  inputMode="email"
                  autoComplete="email"
                  autoCapitalize="none"
                  placeholder="dev@softforge.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="pl-9 h-11 md:h-9 text-base md:text-sm"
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
                  autoComplete={isRegister ? "new-password" : "current-password"}
                  placeholder="Mínimo 8 caracteres"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="pl-9 pr-11 md:pr-9 h-11 md:h-9 text-base md:text-sm"
                  required
                  minLength={8}
                />
                <button
                  type="button"
                  tabIndex={-1}
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Ocultar senha" : "Mostrar senha"}
                  className="absolute right-0.5 md:right-2.5 top-1/2 -translate-y-1/2 h-11 w-11 md:h-8 md:w-8 flex items-center justify-center text-muted-foreground hover:text-foreground transition-colors"
                >
                  {showPassword ? <IconEyeOff size={15} /> : <IconEye size={15} />}
                </button>
              </div>
            </div>

            <Button
              type="submit"
              className="w-full min-h-[44px] md:min-h-0 h-11 md:h-9"
              disabled={loading || googleLoading}
              style={{ backgroundColor: primaryColor }}
            >
              {loading
                ? "Entrando..."
                : isRegister
                  ? "Registrar e Entrar"
                  : "Entrar na Plataforma"}
            </Button>

            {!isRegister && googleEnabled && (
              <>
                <div className="relative flex items-center py-1">
                  <div className="flex-grow border-t border-border" />
                  <span className="mx-3 shrink-0 text-[11px] uppercase tracking-wider text-muted-foreground">
                    ou
                  </span>
                  <div className="flex-grow border-t border-border" />
                </div>

                <Button
                  type="button"
                  variant="outline"
                  className="w-full min-h-[44px] md:min-h-0 h-11 md:h-9 gap-2"
                  disabled={loading || googleLoading}
                  onClick={() => void handleGoogleLogin()}
                >
                  <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
                    <path
                      fill="#4285F4"
                      d="M23.745 12.27c0-.7-.06-1.4-.19-2.07H12v4.51h6.6c-.29 1.52-1.14 2.82-2.4 3.68v3.05h3.88c2.27-2.09 3.665-5.17 3.665-9.17Z"
                    />
                    <path
                      fill="#34A853"
                      d="M12 24c3.24 0 5.95-1.08 7.93-2.91l-3.88-3.05c-1.08.72-2.45 1.16-4.05 1.16-3.12 0-5.77-2.11-6.72-4.96H1.29v3.14C3.26 21.3 7.31 24 12 24Z"
                    />
                    <path
                      fill="#FBBC05"
                      d="M5.28 14.24c-.24-.72-.38-1.49-.38-2.24s.14-1.52.38-2.24V6.62H1.29C.47 8.24 0 10.06 0 12s.47 3.76 1.29 5.38l3.99-3.14Z"
                    />
                    <path
                      fill="#EA4335"
                      d="M12 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C17.95 1.19 15.24 0 12 0 7.31 0 3.26 2.7 1.29 6.62l3.99 3.14c.95-2.85 3.6-4.96 6.72-4.96Z"
                    />
                  </svg>
                  <span>{googleLoading ? "Conectando ao Google..." : "Entrar com Google"}</span>
                </Button>
              </>
            )}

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
