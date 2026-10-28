import React, { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Input } from "@/components/ui/input";
import { PageHeader } from "@/components/ui/page-header";
import { useTheme } from "@/core/theme";
import { useAuth, USER_FONT_SCALE_STORAGE_KEY, type User } from "@/features/auth/AuthContext";
import type { FeatureMetadata } from "@/features/registry";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import {
  IconAlertTriangle,
  IconCamera,
  IconCheck,
  IconKey,
  IconMail,
  IconRefresh,
  IconShieldCheck,
  IconTrash,
  IconTypography,
  IconUpload,
  IconUser,
  IconUserEdit,
} from "@tabler/icons-react";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "profile",
  slug: "perfil",
  aliases: ["profile", "meu-perfil", "minha-conta"],
  label: "Meu Perfil",
  icon: IconUser,
  category: "core",
  order: 120,
  showInSidebar: false,
};

function formatBrDate(iso?: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const dd = String(d.getDate()).padStart(2, "0");
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const yyyy = d.getFullYear();
  return `${dd}/${mm}/${yyyy}`;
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

export const ProfileView: React.FC = () => {
  const { user, updateUser, refreshUser } = useAuth();
  const { activeTheme } = useTheme();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const globalThemeScalePct = parseFontScaleToPct(
    activeTheme?.tokens_override?.typography?.font_scale ||
      activeTheme?.tokens?.typography?.font_scale ||
      activeTheme?.css_variables?.["--sf-font-scale"]
  );

  const [fullName, setFullName] = useState(user?.full_name || "");
  const [email, setEmail] = useState(user?.email || "");
  const [avatarUrl, setAvatarUrl] = useState(user?.avatar_url || "");
  const [hasCustomFontScale, setHasCustomFontScale] = useState<boolean>(
    Boolean(user?.preferred_font_scale && user.preferred_font_scale.trim() !== "")
  );
  const [userFontScalePct, setUserFontScalePct] = useState<number>(() => {
    if (user?.preferred_font_scale && user.preferred_font_scale.trim() !== "") {
      return parseFontScaleToPct(user.preferred_font_scale);
    }
    return globalThemeScalePct;
  });
  const [isSavingProfile, setIsSavingProfile] = useState(false);
  const [isUploadingAvatar, setIsUploadingAvatar] = useState(false);
  const [profileSuccess, setProfileSuccess] = useState<string | null>(null);
  const [profileError, setProfileError] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [isSavingPassword, setIsSavingPassword] = useState(false);
  const [passwordSuccess, setPasswordSuccess] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);

  useEffect(() => {
    if (user) {
      setFullName(user.full_name || "");
      setEmail(user.email || "");
      setAvatarUrl(user.avatar_url || "");
      if (user.preferred_font_scale && user.preferred_font_scale.trim() !== "") {
        setHasCustomFontScale(true);
        setUserFontScalePct(parseFontScaleToPct(user.preferred_font_scale));
      } else {
        setHasCustomFontScale(false);
        setUserFontScalePct(globalThemeScalePct);
      }
    }
  }, [user, globalThemeScalePct]);

  const handleUserFontScaleChange = (nextPct: number) => {
    const clamped = Math.min(125, Math.max(85, nextPct));
    setHasCustomFontScale(true);
    setUserFontScalePct(clamped);
    if (typeof document !== "undefined") {
      document.documentElement.style.setProperty(
        "--sf-font-scale",
        String(Number((clamped / 100).toFixed(4)))
      );
      localStorage.setItem(USER_FONT_SCALE_STORAGE_KEY, `${clamped}%`);
    }
  };

  const handleResetToGlobalThemeScale = async () => {
    setHasCustomFontScale(false);
    setUserFontScalePct(globalThemeScalePct);
    if (typeof document !== "undefined") {
      document.documentElement.style.setProperty(
        "--sf-font-scale",
        String(Number((globalThemeScalePct / 100).toFixed(4)))
      );
      localStorage.removeItem(USER_FONT_SCALE_STORAGE_KEY);
    }
    try {
      const res = await AXIOS_INSTANCE.patch<User>("/api/v1/auth/me", {
        preferred_font_scale: "",
      });
      updateUser(res.data);
      setProfileSuccess(
        `Escala individual restaurada para seguir o tema global (/temas: ${globalThemeScalePct}%).`
      );
      setTimeout(() => setProfileSuccess(null), 3500);
    } catch {
      // ignora silenciosamente se falhar
    }
  };

  const userInitials = (fullName || user?.full_name || "U")
    .split(" ")
    .filter(Boolean)
    .map((n) => n[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setProfileError(null);
    setProfileSuccess(null);

    if (fullName.trim().length < 2) {
      setProfileError("Informe um nome completo com pelo menos 2 caracteres.");
      return;
    }
    if (!email.trim() || !email.includes("@")) {
      setProfileError("Informe um endereço de e-mail válido.");
      return;
    }

    setIsSavingProfile(true);
    try {
      const res = await AXIOS_INSTANCE.patch<User>("/api/v1/auth/me", {
        full_name: fullName.trim(),
        email: email.trim(),
        avatar_url: avatarUrl.trim() || "",
        preferred_font_scale: hasCustomFontScale ? `${userFontScalePct}%` : "",
      });
      updateUser(res.data);
      setProfileSuccess("Dados do perfil atualizados com sucesso!");
      setTimeout(() => setProfileSuccess(null), 3500);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data
          ?.message || "Não foi possível atualizar os dados do perfil.";
      setProfileError(msg);
    } finally {
      setIsSavingProfile(false);
    }
  };

  const handleAvatarFileSelect = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setProfileError(null);
    setProfileSuccess(null);
    setIsUploadingAvatar(true);

    try {
      const formData = new FormData();
      formData.append("file", file);
      const res = await AXIOS_INSTANCE.post<{ avatar_url: string; file_id: string }>(
        "/api/v1/users/me/avatar",
        formData,
        {
          headers: { "Content-Type": "multipart/form-data" },
        }
      );
      setAvatarUrl(res.data.avatar_url);
      await refreshUser();
      setProfileSuccess("Foto de perfil enviada e aplicada com sucesso!");
      setTimeout(() => setProfileSuccess(null), 3500);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data
          ?.message || "Falha ao enviar a imagem de avatar.";
      setProfileError(msg);
    } finally {
      setIsUploadingAvatar(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  };

  const handleRemoveAvatar = async () => {
    setAvatarUrl("");
    setProfileError(null);
    setProfileSuccess(null);
    setIsSavingProfile(true);
    try {
      const res = await AXIOS_INSTANCE.patch<User>("/api/v1/auth/me", {
        avatar_url: "",
      });
      updateUser(res.data);
      setProfileSuccess("Foto de perfil removida.");
      setTimeout(() => setProfileSuccess(null), 3000);
    } catch {
      setProfileError("Não foi possível remover a foto de perfil.");
    } finally {
      setIsSavingProfile(false);
    }
  };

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
      setTimeout(() => setPasswordSuccess(null), 3500);
    } catch (err: unknown) {
      const msg =
        (err as { response?: { data?: { message?: string } } })?.response?.data
          ?.message || "Não foi possível alterar a senha. Verifique sua senha atual.";
      setPasswordError(msg);
    } finally {
      setIsSavingPassword(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        pretitle="Conta do Operador • Identidade & Segurança (/perfil)"
        title="Meu Perfil & Credenciais"
        subtitle="Edite seu nome de exibição, endereço de e-mail, foto de perfil (avatar) e senha de acesso."
        icon={<IconUserEdit size={22} />}
      />

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">
        {/* Card 1: Dados Pessoais & Avatar (2 colunas em telas largas) */}
        <Card className="border-border lg:col-span-2">
          <CardHeader>
            <CardTitle className="text-base font-bold flex items-center gap-2">
              <IconUser size={18} className="text-primary" />
              <span>Dados Pessoais & Foto de Perfil</span>
            </CardTitle>
            <CardDescription className="text-xs">
              Essas informações identificam sua conta na barra lateral, nos registros de auditoria e na equipe do workspace.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleSaveProfile} className="space-y-5">
              {profileSuccess && (
                <div className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
                  <IconCheck size={15} className="shrink-0" />
                  <span>{profileSuccess}</span>
                </div>
              )}

              {profileError && (
                <div className="rounded-md border border-destructive/40 bg-destructive/10 px-3 py-2 text-xs text-destructive flex items-center gap-2">
                  <IconAlertTriangle size={15} className="shrink-0" />
                  <span>{profileError}</span>
                </div>
              )}

              {/* Bloco de Avatar */}
              <div className="flex flex-col sm:flex-row sm:items-center gap-4 rounded-lg border border-border bg-muted/20 p-3.5">
                <div className="relative h-16 w-16 shrink-0 rounded-full border-2 border-primary/30 bg-primary/10 text-primary flex items-center justify-center overflow-hidden font-bold text-lg">
                  {avatarUrl ? (
                    <img
                      src={avatarUrl}
                      alt={fullName || "Avatar"}
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <span>{userInitials}</span>
                  )}
                </div>

                <div className="flex-1 min-w-0 space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept="image/png,image/jpeg,image/webp,image/gif"
                      onChange={handleAvatarFileSelect}
                      className="hidden"
                    />
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={isUploadingAvatar}
                      onClick={() => fileInputRef.current?.click()}
                      className="h-8 text-xs gap-1.5"
                    >
                      <IconUpload size={14} className="text-primary" />
                      <span>
                        {isUploadingAvatar ? "Enviando foto..." : "Enviar Foto do Computador"}
                      </span>
                    </Button>

                    {avatarUrl && (
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        onClick={handleRemoveAvatar}
                        disabled={isSavingProfile}
                        className="h-8 text-xs gap-1.5 text-destructive hover:text-destructive hover:bg-destructive/10"
                      >
                        <IconTrash size={14} />
                        <span>Remover Foto</span>
                      </Button>
                    )}
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    Formatos aceitos: PNG, JPG ou WebP. Você também pode informar uma URL externa de avatar no campo abaixo.
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground block">
                    Nome Completo de Exibição
                  </label>
                  <ClearableInput
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    onClear={() => setFullName("")}
                    leftIcon={<IconUser size={14} />}
                    placeholder="Seu nome completo..."
                  />
                </div>

                <div className="space-y-1.5">
                  <label className="text-xs font-semibold text-foreground block">
                    Endereço de E-mail
                  </label>
                  <ClearableInput
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    onClear={() => setEmail("")}
                    leftIcon={<IconMail size={14} />}
                    placeholder="voce@empresa.com"
                  />
                </div>
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-foreground block">
                  URL da Foto / Avatar (Opcional)
                </label>
                <ClearableInput
                  value={avatarUrl}
                  onChange={(e) => setAvatarUrl(e.target.value)}
                  onClear={() => setAvatarUrl("")}
                  leftIcon={<IconCamera size={14} />}
                  placeholder="https://... ou /api/v1/storage/files/.../download"
                />
              </div>

              <hr className="border-border" />

              {/* Escala Individual de Tipografia (Apenas Minha Sessão/Conta) */}
              <div className="space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div>
                    <label className="text-xs font-semibold uppercase text-muted-foreground flex items-center gap-1.5">
                      <IconTypography size={16} className="text-primary" />
                      <span>Escala de Fontes da Minha Sessão (Apenas Meu Perfil)</span>
                    </label>
                    <p className="text-[11px] text-muted-foreground mt-0.5">
                      {hasCustomFontScale ? (
                        <>
                          Escala individual ativa (<strong>{userFontScalePct}%</strong>), sobrescrevendo o padrão global do workspace (<code>/temas: {globalThemeScalePct}%</code>) apenas para você.
                        </>
                      ) : (
                        <>
                          Seguindo atualmente o padrão global configurado no workspace (<code>/temas: {globalThemeScalePct}%</code>).
                        </>
                      )}
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    {hasCustomFontScale && (
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={handleResetToGlobalThemeScale}
                        className="h-8 text-xs gap-1"
                        title="Voltar a usar a escala definida globalmente em /temas"
                      >
                        <IconRefresh size={13} />
                        <span>Seguir Padrão Global ({globalThemeScalePct}%)</span>
                      </Button>
                    )}

                    <div className="flex items-center">
                      <input
                        type="number"
                        min={85}
                        max={125}
                        value={userFontScalePct}
                        onChange={(e) => {
                          const val = parseInt(e.target.value) || 100;
                          handleUserFontScaleChange(val);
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
                      value={userFontScalePct}
                      onChange={(e) => handleUserFontScaleChange(parseInt(e.target.value))}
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

                  {/* Mini preview da escala individual */}
                  <div className="flex flex-col items-center gap-1 pl-3 border-l border-border/60">
                    <div className="w-10 h-10 rounded-md bg-primary/20 border-2 border-primary flex items-center justify-center transition-all duration-150">
                      <span
                        className="font-bold text-primary leading-none select-none transition-all duration-150"
                        style={{ fontSize: `${Math.round(14 * (userFontScalePct / 100))}px` }}
                      >
                        Aa
                      </span>
                    </div>
                    <span className="text-[10px] font-mono text-muted-foreground">
                      {userFontScalePct}%
                    </span>
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-md border border-border/70 bg-muted/20 p-3 text-xs">
                <div>
                  <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground block">
                    ID Técnico do Usuário
                  </span>
                  <code className="font-mono text-xs font-semibold text-primary break-all">
                    {user?.id || "—"}
                  </code>
                </div>
                <div>
                  <span className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground block">
                    Conta Criada Em
                  </span>
                  <span className="font-mono text-xs font-semibold text-foreground">
                    {formatBrDate(user?.created_at)}
                  </span>
                </div>
              </div>

              <div className="flex items-center justify-end pt-1">
                <Button type="submit" disabled={isSavingProfile} className="gap-1.5">
                  <IconCheck size={16} />
                  <span>{isSavingProfile ? "Salvando..." : "Salvar Dados do Perfil"}</span>
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>

        {/* Card 2: Segurança & Alteração de Senha */}
        <Card className="border-border">
          <CardHeader>
            <CardTitle className="text-base font-bold flex items-center gap-2">
              <IconKey size={18} className="text-primary" />
              <span>Alterar Senha</span>
            </CardTitle>
            <CardDescription className="text-xs">
              Atualize periodicamente sua senha de acesso. Mínimo obrigatório de 8 caracteres.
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
                <label className="text-xs font-semibold text-foreground block">
                  Senha Atual
                </label>
                <Input
                  type="password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  placeholder="••••••••"
                  autoComplete="current-password"
                  className="h-9 text-xs"
                />
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-foreground block">
                  Nova Senha (mín. 8 caracteres)
                </label>
                <Input
                  type="password"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="Nova senha forte..."
                  autoComplete="new-password"
                  className="h-9 text-xs"
                />
              </div>

              <div className="space-y-1.5">
                <label className="text-xs font-semibold text-foreground block">
                  Confirmar Nova Senha
                </label>
                <Input
                  type="password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Repita a nova senha..."
                  autoComplete="new-password"
                  className="h-9 text-xs"
                />
              </div>

              <Button
                type="submit"
                variant="outline"
                disabled={isSavingPassword}
                className="w-full gap-1.5"
              >
                <IconShieldCheck size={16} className="text-primary" />
                <span>{isSavingPassword ? "Atualizando Senha..." : "Atualizar Senha"}</span>
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

export default ProfileView;
