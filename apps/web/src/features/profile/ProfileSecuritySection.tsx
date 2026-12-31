import React, { useCallback, useEffect, useState } from "react";
import {
  IconAlertTriangle,
  IconCheck,
  IconDevices,
  IconKey,
  IconLogout,
  IconShieldCheck,
  IconShieldLock,
} from "@tabler/icons-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/features/auth/AuthContext";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { OAuthTransferDialog, OAuthUnlinkDialog } from "./OAuthAccountDialogs";
import {
  type OAuthTransferPreview,
  type UserSecuritySummary,
  authorizeLinkOAuthAccount,
  confirmOAuthTransfer,
  getMySecurity,
  previewOAuthTransfer,
  revokeOtherSessions,
  unlinkOAuthAccount,
} from "./profileApi";

const OAUTH_LINK_ERROR_MESSAGES: Record<string, string> = {
  already_linked: "Esta conta Google já está vinculada a outro usuário do SoftForge.",
  cancelled: "Vínculo com o Google cancelado.",
  not_configured: "Login/Vínculo com Google ainda não está configurado neste servidor.",
  unverified_email: "O e-mail da conta Google precisa estar verificado.",
  session_mismatch: "Sua sessão mudou durante o vínculo. Tente novamente.",
  oauth_failed: "Não foi possível concluir o vínculo com o Google.",
};

const PROVIDER_LABELS: Record<string, string> = {
  google: "Google",
  github: "GitHub",
};

function formatProviderName(provider: string): string {
  const clean = provider.trim().toLowerCase();
  return PROVIDER_LABELS[clean] || clean.charAt(0).toUpperCase() + clean.slice(1);
}

function apiErrorMessage(err: unknown, fallback: string): string {
  return (
    (err as { response?: { data?: { message?: string } } })?.response?.data?.message || fallback
  );
}

export const ProfileSecuritySection: React.FC = () => {
  const { user } = useAuth();

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [isSavingPassword, setIsSavingPassword] = useState(false);
  const [passwordSuccess, setPasswordSuccess] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);

  const [security, setSecurity] = useState<UserSecuritySummary | null>(null);
  const [loadingSecurity, setLoadingSecurity] = useState(false);
  const [revokingOthers, setRevokingOthers] = useState(false);
  const [linkingGoogle, setLinkingGoogle] = useState(false);
  const [unlinkingGoogle, setUnlinkingGoogle] = useState(false);
  const [confirmingUnlink, setConfirmingUnlink] = useState(false);
  const [transfer, setTransfer] = useState<{
    ticket: string;
    preview: OAuthTransferPreview;
  } | null>(null);
  const [transferring, setTransferring] = useState(false);
  const [oauthFeedback, setOauthFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);
  const [sessionsFeedback, setSessionsFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const loadSecurity = useCallback(async () => {
    setLoadingSecurity(true);
    try {
      const data = await getMySecurity();
      setSecurity(data);
    } catch {
      // Mantém fallback com e-mail do AuthContext se indisponível
    } finally {
      setLoadingSecurity(false);
    }
  }, []);

  useEffect(() => {
    void loadSecurity();
  }, [loadSecurity]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    const linked = params.get("oauth_linked");
    const oauthErr = params.get("oauth_error");
    const transferTicket = params.get("oauth_transfer");
    if (!linked && !oauthErr && !transferTicket) return;

    if (transferTicket) {
      previewOAuthTransfer(transferTicket)
        .then((preview) => setTransfer({ ticket: transferTicket, preview }))
        .catch((err: unknown) =>
          setOauthFeedback({
            type: "error",
            text: apiErrorMessage(err, "Não foi possível vincular a conta Google."),
          })
        );
    } else if (linked) {
      setOauthFeedback({
        type: "success",
        text: `Conta ${formatProviderName(linked)} vinculada com sucesso! Você já pode usá-la para fazer login.`,
      });
    } else if (oauthErr) {
      setOauthFeedback({
        type: "error",
        text:
          OAUTH_LINK_ERROR_MESSAGES[oauthErr] ||
          "Não foi possível vincular a conta Google.",
      });
    }

    params.delete("oauth_linked");
    params.delete("oauth_error");
    params.delete("oauth_transfer");
    const nextSearch = params.toString();
    const nextUrl = `${window.location.pathname}${nextSearch ? `?${nextSearch}` : ""}${window.location.hash}`;
    window.history.replaceState({}, "", nextUrl);
  }, []);

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPasswordError(null);
    setPasswordSuccess(null);

    if (newPassword.length < 8) {
      setPasswordError("A nova senha deve conter pelo menos 8 caracteres.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordError("A confirmação da nova senha não coincide.");
      return;
    }

    setIsSavingPassword(true);
    try {
      await AXIOS_INSTANCE.post("/api/v1/auth/me/password", {
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setPasswordSuccess("Senha alterada com sucesso!");
      void loadSecurity();
      window.setTimeout(() => setPasswordSuccess(null), 3500);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data
          ?.message || "Não foi possível alterar a senha. Verifique sua senha atual.";
      setPasswordError(msg);
    } finally {
      setIsSavingPassword(false);
    }
  };

  const handleRevokeOthers = async () => {
    setRevokingOthers(true);
    setSessionsFeedback(null);
    try {
      const result = await revokeOtherSessions();
      setSecurity((prev) =>
        prev
          ? { ...prev, active_sessions_count: result.active_sessions_count }
          : {
              email: user?.email || "",
              has_password: true,
              oauth_providers: [],
              active_sessions_count: result.active_sessions_count,
            }
      );
      setSessionsFeedback({ type: "success", text: result.message });
      window.setTimeout(() => setSessionsFeedback(null), 4000);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data
          ?.message || "Não foi possível encerrar as outras sessões.";
      setSessionsFeedback({ type: "error", text: msg });
    } finally {
      setRevokingOthers(false);
    }
  };

  const handleLinkGoogle = async () => {
    setLinkingGoogle(true);
    setOauthFeedback(null);
    try {
      const { authorization_url } = await authorizeLinkOAuthAccount("google", "/conta/seguranca");
      window.location.assign(authorization_url);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data
          ?.message || "Não foi possível iniciar o vínculo com o Google.";
      setOauthFeedback({ type: "error", text: msg });
      setLinkingGoogle(false);
    }
  };

  const handleUnlinkGoogle = async () => {
    setUnlinkingGoogle(true);
    setOauthFeedback(null);
    try {
      const updated = await unlinkOAuthAccount("google");
      setSecurity(updated);
      setOauthFeedback({
        type: "success",
        text: "Google desvinculado. Entre com e-mail e senha.",
      });
    } catch (err: unknown) {
      setOauthFeedback({
        type: "error",
        text: apiErrorMessage(err, "Não foi possível desvincular a conta Google."),
      });
    } finally {
      setUnlinkingGoogle(false);
      setConfirmingUnlink(false);
    }
  };

  const handleConfirmTransfer = async () => {
    if (!transfer) return;
    setTransferring(true);
    try {
      setSecurity(await confirmOAuthTransfer(transfer.ticket));
      setOauthFeedback({
        type: "success",
        text: "Pronto. O Google agora entra neste cadastro.",
      });
    } catch (err: unknown) {
      setOauthFeedback({
        type: "error",
        text: apiErrorMessage(err, "Não foi possível trocar a conta Google de cadastro."),
      });
    } finally {
      setTransferring(false);
      setTransfer(null);
    }
  };

  const activeCount = security?.active_sessions_count ?? 1;
  const isGoogleLinked = Boolean(security?.oauth_providers?.includes("google"));
  const googleAccount = security?.oauth_accounts?.find((acc) => acc.provider === "google");
  const isGoogleConfigured = security?.google_oauth_configured ?? true;
  const oauthLabel =
    security && security.oauth_providers.length > 0
      ? security.oauth_providers.map(formatProviderName).join(", ")
      : "Nenhum provedor vinculado";

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
        <Card className="border-border lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-base font-bold flex items-center gap-2">
              <IconKey size={18} className="text-primary" />
              <span>Alterar Senha</span>
            </CardTitle>
            <CardDescription className="text-xs">
              Atualize periodicamente sua senha de acesso (mínimo de 8 caracteres). Suas demais sessões permanecem ativas.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleChangePassword} className="space-y-4">
              {passwordSuccess && (
                <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
                  <IconShieldCheck size={15} className="shrink-0" />
                  <span>{passwordSuccess}</span>
                </div>
              )}

              {passwordError && (
                <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive flex items-center gap-2">
                  <IconAlertTriangle size={15} className="shrink-0" />
                  <span>{passwordError}</span>
                </div>
              )}

              <div className="space-y-1.5">
                <label
                  htmlFor="profile-sec-current-pw"
                  className="text-xs font-normal text-muted-foreground block"
                >
                  Senha Atual
                </label>
                <Input
                  id="profile-sec-current-pw"
                  type="password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  placeholder="••••••••"
                  autoComplete="current-password"
                  className="h-9 text-xs"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label
                    htmlFor="profile-sec-new-pw"
                    className="text-xs font-normal text-muted-foreground block"
                  >
                    Nova Senha (mín. 8 caracteres)
                  </label>
                  <Input
                    id="profile-sec-new-pw"
                    type="password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Nova senha forte..."
                    autoComplete="new-password"
                    className="h-9 text-xs"
                  />
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor="profile-sec-confirm-pw"
                    className="text-xs font-normal text-muted-foreground block"
                  >
                    Confirmar Nova Senha
                  </label>
                  <Input
                    id="profile-sec-confirm-pw"
                    type="password"
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Repita a nova senha..."
                    autoComplete="new-password"
                    className="h-9 text-xs"
                  />
                </div>
              </div>

              <div className="flex justify-end pt-1">
                <Button type="submit" disabled={isSavingPassword} className="gap-1.5">
                  <IconShieldCheck size={16} />
                  <span>{isSavingPassword ? "Atualizando Senha..." : "Atualizar Senha"}</span>
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>

        <Card className="border-border lg:col-span-1">
          <CardHeader>
            <CardTitle className="text-base font-bold flex items-center gap-2">
              <IconShieldLock size={18} className="text-primary" />
              <span>Resumo de Acesso &amp; Sessões</span>
            </CardTitle>
            <CardDescription className="text-xs">
              Métodos de autenticação configurados e sessões abertas para sua conta.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {sessionsFeedback && (
              <div
                className={
                  sessionsFeedback.type === "success"
                    ? "rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2"
                    : "rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive flex items-center gap-2"
                }
              >
                {sessionsFeedback.type === "success" ? (
                  <IconCheck size={15} className="shrink-0" />
                ) : (
                  <IconAlertTriangle size={15} className="shrink-0" />
                )}
                <span>{sessionsFeedback.text}</span>
              </div>
            )}

            <div className="space-y-2.5 rounded-md border border-border/80 bg-muted/20 p-3 text-xs">
              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground block">
                  E-mail da Conta
                </span>
                <span className="font-medium text-foreground break-all">
                  {security?.email || user?.email || "—"}
                </span>
              </div>

              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground block">
                  Senha Local
                </span>
                <span className="font-medium text-foreground">
                  {security
                    ? security.has_password
                      ? "Configurada"
                      : "Não definida — acesso social"
                    : loadingSecurity
                      ? "Carregando..."
                      : "Configurada"}
                </span>
              </div>

              <div>
                <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground block">
                  Contas Conectadas (OAuth)
                </span>
                <span className="font-medium text-foreground block">{oauthLabel}</span>
                {googleAccount?.provider_email && (
                  <span className="text-[11px] text-muted-foreground block break-all mt-0.5">
                    {googleAccount.provider_email}
                  </span>
                )}
              </div>

              {oauthFeedback && (
                <div
                  className={
                    oauthFeedback.type === "success"
                      ? "rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-2 text-[11px] text-emerald-700 dark:text-emerald-300 flex items-center gap-2"
                      : "rounded-md border border-destructive/40 bg-destructive/10 px-2.5 py-2 text-[11px] text-destructive flex items-center gap-2"
                  }
                >
                  {oauthFeedback.type === "success" ? (
                    <IconCheck size={14} className="shrink-0" />
                  ) : (
                    <IconAlertTriangle size={14} className="shrink-0" />
                  )}
                  <span>{oauthFeedback.text}</span>
                </div>
              )}

              <div className="pt-1 flex flex-col gap-1.5">
                {isGoogleLinked ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={loadingSecurity || unlinkingGoogle}
                    onClick={() => {
                      // Sem senha local a API recusa e explica o que fazer.
                      if (security?.has_password) setConfirmingUnlink(true);
                      else void handleUnlinkGoogle();
                    }}
                    className="w-full text-xs"
                  >
                    {unlinkingGoogle ? "Desvinculando Google..." : "Desvincular conta Google"}
                  </Button>
                ) : (
                  <>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={loadingSecurity || linkingGoogle || !isGoogleConfigured}
                      onClick={() => void handleLinkGoogle()}
                      className="w-full text-xs"
                    >
                      {linkingGoogle ? "Redirecionando para Google..." : "Vincular conta Google"}
                    </Button>
                    {!loadingSecurity && !isGoogleConfigured && (
                      <span className="text-[10px] text-muted-foreground">
                        OAuth do Google ainda não configurado neste servidor.
                      </span>
                    )}
                  </>
                )}
              </div>

              <div className="pt-1 border-t border-border/70 flex items-center justify-between gap-2">
                <span className="text-muted-foreground flex items-center gap-1.5">
                  <IconDevices size={14} className="text-primary" />
                  <span>Sessões Ativas</span>
                </span>
                <strong
                  data-testid="profile-active-sessions-count"
                  className="font-mono text-sm text-foreground"
                >
                  {activeCount}
                </strong>
              </div>
            </div>

            <Button
              type="button"
              variant="outline"
              disabled={loadingSecurity || revokingOthers || activeCount <= 1}
              onClick={() => void handleRevokeOthers()}
              className="w-full gap-1.5"
            >
              <IconLogout size={15} />
              <span>{revokingOthers ? "Encerrando..." : "Encerrar outras sessões"}</span>
            </Button>
          </CardContent>
        </Card>

        {transfer && (
          <OAuthTransferDialog
            preview={transfer.preview}
            busy={transferring}
            onConfirm={() => void handleConfirmTransfer()}
            onClose={() => setTransfer(null)}
          />
        )}
        {confirmingUnlink && (
          <OAuthUnlinkDialog
            googleEmail={googleAccount?.provider_email || "esta conta Google"}
            accountEmail={security?.email || user?.email || ""}
            busy={unlinkingGoogle}
            onConfirm={() => void handleUnlinkGoogle()}
            onClose={() => setConfirmingUnlink(false)}
          />
        )}
      </div>
  );
};
