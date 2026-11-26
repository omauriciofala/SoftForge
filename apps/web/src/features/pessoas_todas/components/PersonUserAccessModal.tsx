import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCopy,
  IconKey,
  IconMail,
  IconShieldCheck,
  IconSparkles,
  IconUserPlus,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect } from "@/components/ui/searchable-select";
import type { PessoasPerson } from "../pessoasApi";

export interface PersonUserAccessFeedback {
  type: "success" | "error";
  text: string;
}

export interface PersonUserAccessModalProps {
  open: boolean;
  person: PessoasPerson | null;
  workspaceId?: string;
  currentUserRole?: string;
  onClose: () => void;
  onBeforeNavigateAway?: () => void;
  onCompleted?: (feedback: PersonUserAccessFeedback) => void | Promise<void>;
}

interface WorkspaceRoleOption {
  role_key: string;
  name: string;
  base_role: "owner" | "admin" | "member" | "viewer";
  is_system: boolean;
}

function generateSuggestedPassword(): string {
  const upper = "ABCDEFGHJKLMNPQRSTUVWXYZ";
  const lower = "abcdefghijkmnopqrstuvwxyz";
  const digits = "23456789";
  const symbols = "@#$!";
  const all = upper + lower + digits + symbols;
  const pick = (chars: string) => chars[Math.floor(Math.random() * chars.length)];
  const parts = [pick(upper), pick(lower), pick(digits), pick(symbols)];
  for (let i = 0; i < 8; i += 1) parts.push(pick(all));
  return parts.join("");
}

/**
 * Modal reutilizável de provisionamento e gestão de credenciais/RBAC vinculado a uma Pessoa.
 */
export const PersonUserAccessModal: React.FC<PersonUserAccessModalProps> = ({
  open,
  person,
  workspaceId,
  currentUserRole,
  onClose,
  onBeforeNavigateAway,
  onCompleted,
}) => {
  const { navigate } = useRouter();
  const [wsRolesList, setWsRolesList] = useState<WorkspaceRoleOption[]>([]);
  const [userAccessMode, setUserAccessMode] = useState<"direct" | "invite">("direct");
  const [userAccessEmail, setUserAccessEmail] = useState("");
  const [userAccessRoleKey, setUserAccessRoleKey] = useState("member");
  const [userAccessPassword, setUserAccessPassword] = useState("");
  const [userAccessNewResetPwd, setUserAccessNewResetPwd] = useState("");
  const [userAccessSaving, setUserAccessSaving] = useState(false);
  const [userAccessCopied, setUserAccessCopied] = useState<string | null>(null);
  const [localError, setLocalError] = useState<string | null>(null);

  const loadRoles = useCallback(async () => {
    if (!workspaceId) return;
    try {
      const res = await AXIOS_INSTANCE.get<WorkspaceRoleOption[]>(
        `/api/v1/workspaces/${workspaceId}/roles`
      );
      if (Array.isArray(res.data)) {
        setWsRolesList(res.data);
      }
    } catch {
      // Fallback para papéis nativos
    }
  }, [workspaceId]);

  useEffect(() => {
    if (!open || !person) return;
    setLocalError(null);
    setUserAccessMode("direct");
    setUserAccessEmail(person.user_email || person.ct_main_email || "");
    setUserAccessRoleKey(
      person.custom_role_key && person.custom_role_key !== "owner"
        ? person.custom_role_key
        : person.workspace_role && person.workspace_role !== "owner"
          ? person.workspace_role
          : "member"
    );
    setUserAccessPassword(generateSuggestedPassword());
    setUserAccessNewResetPwd("");
    void loadRoles();
  }, [open, person, loadRoles]);

  const wsRoleSelectOptions = useMemo(() => {
    if (wsRolesList.length === 0) {
      return [
        { value: "admin", label: "Administrador (Admin)" },
        { value: "member", label: "Colaborador (Member)" },
        { value: "viewer", label: "Visualizador (Viewer)" },
      ];
    }
    return wsRolesList
      .filter((r) => r.role_key !== "owner")
      .map((r) => ({
        value: r.role_key,
        label: r.name,
        subtitle: r.is_system
          ? `Nativo (${r.base_role.toUpperCase()})`
          : `Customizado · Base ${r.base_role.toUpperCase()}`,
      }));
  }, [wsRolesList]);

  const handleCopyAccessSecret = async (val: string, key: string) => {
    try {
      await navigator.clipboard.writeText(val);
      setUserAccessCopied(key);
      window.setTimeout(() => setUserAccessCopied(null), 1800);
    } catch {
      // ignore
    }
  };

  const handleProvisionUserFromPerson = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !person || !userAccessEmail.trim()) return;
    setUserAccessSaving(true);
    setLocalError(null);

    const matchedRole = wsRolesList.find((r) => r.role_key === userAccessRoleKey);
    const baseRole = matchedRole ? matchedRole.base_role : "member";

    try {
      let fb: PersonUserAccessFeedback;
      if (userAccessMode === "direct") {
        const res = await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${workspaceId}/members`,
          {
            email: userAccessEmail.trim(),
            role: baseRole,
            custom_role_key: userAccessRoleKey,
            person_id: person.id,
            initial_password: userAccessPassword.trim() || undefined,
          }
        );
        fb = {
          type: "success",
          text: res.data?.user_created
            ? `Usuário criado com senha inicial e vinculado a #${person.code} — ${person.name}!`
            : `Conta existente vinculada com sucesso a #${person.code} — ${person.name}!`,
        };
      } else {
        await AXIOS_INSTANCE.post(`/api/v1/workspaces/${workspaceId}/invites`, {
          email: userAccessEmail.trim(),
          role: baseRole,
          custom_role_key: userAccessRoleKey,
          person_id: person.id,
        });
        fb = {
          type: "success",
          text: `Convite de 7 dias enviado para '${userAccessEmail.trim()}' vinculado a #${person.code} — ${person.name}!`,
        };
      }
      onClose();
      await onCompleted?.(fb);
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setLocalError(
        apiErr?.response?.data?.message ||
          apiErr?.response?.data?.detail ||
          "Não foi possível criar/convidar o usuário para esta pessoa."
      );
    } finally {
      setUserAccessSaving(false);
    }
  };

  const handleUpdatePersonWorkspaceRole = async () => {
    if (!workspaceId || !person?.user_id) return;
    setUserAccessSaving(true);
    setLocalError(null);
    const matchedRole = wsRolesList.find((r) => r.role_key === userAccessRoleKey);
    const baseRole = matchedRole ? matchedRole.base_role : "member";
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${workspaceId}/members/${person.user_id}`,
        {
          role: baseRole,
          custom_role_key: userAccessRoleKey,
          reactivate_person_access: Boolean(person.access_suspended),
        }
      );
      onClose();
      await onCompleted?.({
        type: "success",
        text: `Papel RBAC de ${person.name} atualizado com sucesso!`,
      });
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setLocalError(
        apiErr?.response?.data?.message ||
          apiErr?.response?.data?.detail ||
          "Não foi possível atualizar o papel do usuário."
      );
    } finally {
      setUserAccessSaving(false);
    }
  };

  const handleResetPersonUserPassword = async () => {
    if (!workspaceId || !person?.user_id || userAccessNewResetPwd.trim().length < 8) {
      return;
    }
    setUserAccessSaving(true);
    setLocalError(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/members/${person.user_id}/reset-password`,
        {
          new_password: userAccessNewResetPwd.trim(),
        }
      );
      setUserAccessNewResetPwd("");
      onClose();
      await onCompleted?.({
        type: "success",
        text: `Senha de acesso de ${person.name} redefinida com sucesso!`,
      });
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setLocalError(
        apiErr?.response?.data?.message ||
          apiErr?.response?.data?.detail ||
          "Não foi possível redefinir a senha deste usuário."
      );
    } finally {
      setUserAccessSaving(false);
    }
  };

  const handleRevokePersonUserAccess = async () => {
    if (!workspaceId || !person?.user_id) return;
    setUserAccessSaving(true);
    setLocalError(null);
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/members/${person.user_id}`
      );
      onClose();
      await onCompleted?.({
        type: "success",
        text: `Acesso de usuário de ${person.name} revogado. O cadastro da Pessoa foi mantido.`,
      });
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setLocalError(
        apiErr?.response?.data?.message ||
          apiErr?.response?.data?.detail ||
          "Não foi possível revogar o acesso deste usuário."
      );
    } finally {
      setUserAccessSaving(false);
    }
  };

  const handleOpenMembers = () => {
    if (!person) return;
    const personRef = person.slug || person.id;
    onClose();
    onBeforeNavigateAway?.();
    navigate(`/pes/usuarios/membros?person=${encodeURIComponent(personRef)}`);
  };

  return (
    <Modal
      open={open && Boolean(person)}
      onClose={onClose}
      size="lg"
      icon={<IconShieldCheck size={18} />}
      title={
        person?.user_id
          ? "Gerenciar Usuário de Acesso & RBAC"
          : "Criar Usuário de Acesso a partir de Pessoa"
      }
      subtitle={person ? `#${person.code} — ${person.name}` : undefined}
    >
      {person && (
        <div className="space-y-4 text-xs">
          {localError && (
            <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive">
              {localError}
            </div>
          )}

          {!person.user_id ? (
            <form onSubmit={handleProvisionUserFromPerson} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setUserAccessMode("direct")}
                  className={`flex items-center gap-2 rounded-lg border px-3 py-2.5 text-left transition-colors ${
                    userAccessMode === "direct"
                      ? "border-primary bg-primary/10 font-semibold text-foreground"
                      : "border-border bg-background text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <IconKey size={15} className="shrink-0 text-primary" />
                  <div>
                    <div>Acesso Imediato</div>
                    <div className="text-[10px] font-normal text-muted-foreground">
                      Cria login com senha inicial
                    </div>
                  </div>
                </button>

                <button
                  type="button"
                  onClick={() => setUserAccessMode("invite")}
                  className={`flex items-center gap-2 rounded-lg border px-3 py-2.5 text-left transition-colors ${
                    userAccessMode === "invite"
                      ? "border-primary bg-primary/10 font-semibold text-foreground"
                      : "border-border bg-background text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <IconMail size={15} className="shrink-0 text-primary" />
                  <div>
                    <div>Convite por Link (7 dias)</div>
                    <div className="text-[10px] font-normal text-muted-foreground">
                      Usuário define a própria senha
                    </div>
                  </div>
                </button>
              </div>

              <div>
                <label className="block font-normal text-muted-foreground text-xs mb-1">
                  E-mail de Login do Usuário <span className="text-destructive">*</span>
                </label>
                <ClearableInput
                  type="email"
                  value={userAccessEmail}
                  onChange={(e) => setUserAccessEmail(e.target.value)}
                  onClear={() => setUserAccessEmail("")}
                  placeholder="usuario@empresa.com.br"
                  required
                />
              </div>

              <div>
                <label className="block font-normal text-muted-foreground text-xs mb-1">
                  Papel & Cargo RBAC no Workspace
                </label>
                <SearchableSelect
                  value={userAccessRoleKey}
                  onChange={setUserAccessRoleKey}
                  options={wsRoleSelectOptions}
                  placeholder="Selecione o papel de acesso"
                />
              </div>

              {userAccessMode === "direct" && (
                <div className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <label className="font-normal text-muted-foreground text-xs">
                      Senha Inicial de Acesso
                    </label>
                    <div className="flex items-center gap-1.5">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => setUserAccessPassword(generateSuggestedPassword())}
                      >
                        <IconSparkles size={13} className="mr-1" />
                        Gerar
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={!userAccessPassword}
                        onClick={() => void handleCopyAccessSecret(userAccessPassword, "prov_pwd")}
                      >
                        <IconCopy size={13} className="mr-1" />
                        {userAccessCopied === "prov_pwd" ? "Copiado!" : "Copiar"}
                      </Button>
                    </div>
                  </div>
                  <ClearableInput
                    value={userAccessPassword}
                    onChange={(e) => setUserAccessPassword(e.target.value)}
                    onClear={() => setUserAccessPassword("")}
                    placeholder="Mínimo 8 caracteres (se o e-mail já tiver conta, ela será vinculada)"
                  />
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3.5">
                <Button type="button" size="sm" variant="ghost" onClick={handleOpenMembers}>
                  Abrir em Pessoas › Usuários
                </Button>

                <div className="flex items-center gap-2">
                  <Button type="button" size="sm" variant="outline" onClick={onClose}>
                    Cancelar
                  </Button>
                  <Button
                    type="submit"
                    size="sm"
                    disabled={userAccessSaving || !userAccessEmail.trim()}
                  >
                    <IconUserPlus size={14} className="mr-1.5" />
                    {userAccessSaving
                      ? "Salvando..."
                      : userAccessMode === "direct"
                        ? "Criar / Vincular Usuário"
                        : "Gerar Convite de 7 Dias"}
                  </Button>
                </div>
              </div>
            </form>
          ) : (
            <div className="space-y-4">
              <div className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-foreground">
                    {person.user_email || person.ct_main_email || "Conta vinculada"}
                  </span>
                  <span
                    className={`font-medium ${
                      person.access_suspended
                        ? "text-destructive"
                        : "text-emerald-600 dark:text-emerald-400"
                    }`}
                  >
                    {person.access_suspended
                      ? "Acesso Suspenso (Pessoa inativa/bloqueada)"
                      : `Ativo · ${person.workspace_role_label || person.workspace_role || "Membro"}`}
                  </span>
                </div>
              </div>

              <div className="rounded-lg border border-border p-3.5 space-y-2.5">
                <div className="font-semibold text-foreground">
                  Papel & Permissões no Workspace
                </div>
                {person.workspace_role === "owner" ? (
                  <p className="text-[11px] text-muted-foreground">
                    Esta pessoa é a <strong>Proprietária (Owner)</strong> do Workspace e possui
                    acesso total protegido.
                  </p>
                ) : (
                  <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                    <div className="flex-1">
                      <SearchableSelect
                        value={userAccessRoleKey}
                        onChange={setUserAccessRoleKey}
                        options={wsRoleSelectOptions}
                        placeholder="Selecione o papel RBAC"
                      />
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      disabled={userAccessSaving}
                      onClick={() => void handleUpdatePersonWorkspaceRole()}
                    >
                      {userAccessSaving ? "Salvando..." : "Salvar"}
                    </Button>
                  </div>
                )}
              </div>

              {!(person.workspace_role === "owner" && currentUserRole !== "owner") && (
                <div className="rounded-lg border border-border p-3.5 space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">
                      Redefinir Senha de Acesso
                    </span>
                    <div className="flex items-center gap-1.5">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => setUserAccessNewResetPwd(generateSuggestedPassword())}
                      >
                        <IconSparkles size={13} className="mr-1" />
                        Gerar
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={!userAccessNewResetPwd}
                        onClick={() =>
                          void handleCopyAccessSecret(userAccessNewResetPwd, "reset_pwd")
                        }
                      >
                        <IconCopy size={13} className="mr-1" />
                        {userAccessCopied === "reset_pwd" ? "Copiado!" : "Copiar"}
                      </Button>
                    </div>
                  </div>
                  <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                    <div className="flex-1">
                      <ClearableInput
                        value={userAccessNewResetPwd}
                        onChange={(e) => setUserAccessNewResetPwd(e.target.value)}
                        onClear={() => setUserAccessNewResetPwd("")}
                        placeholder="Nova senha (mínimo 8 caracteres)"
                      />
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={userAccessSaving || userAccessNewResetPwd.trim().length < 8}
                      onClick={() => void handleResetPersonUserPassword()}
                    >
                      <IconKey size={14} className="mr-1.5" />
                      Redefinir Senha
                    </Button>
                  </div>
                </div>
              )}

              {person.workspace_role !== "owner" && (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-destructive/30 bg-destructive/5 p-3">
                  <div className="text-[11px] text-muted-foreground max-w-xs">
                    Revoga o acesso ao Workspace mantendo o cadastro da Pessoa (#
                    {person.code}) intacto no diretório.
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    disabled={userAccessSaving}
                    onClick={() => void handleRevokePersonUserAccess()}
                  >
                    Revogar Acesso
                  </Button>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                <Button type="button" size="sm" variant="ghost" onClick={handleOpenMembers}>
                  Abrir em Pessoas › Usuários
                </Button>
                <Button type="button" size="sm" variant="outline" onClick={onClose}>
                  Fechar
                </Button>
              </div>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
};
export default PersonUserAccessModal;
