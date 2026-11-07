import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconCheck,
  IconCopy,
  IconEdit,
  IconKey,
  IconLock,
  IconMail,
  IconPlus,
  IconRefresh,
  IconShieldCheck,
  IconShieldLock,
  IconTrash,
  IconUserCheck,
  IconUserPlus,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, ListingHeader, PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import type { SlicePermissionFlags } from "@/components/ui/slice-settings-drawer";
import {
  getAppMetadata,
  getFeatureBasePath,
  getRegisteredFeatures,
  type FeatureMetadata,
  type SubNavGroup,
} from "@/features/registry";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";

export const MEMBERS_SUB_NAV: SubNavGroup[] = [
  {
    id: "equipe-acesso",
    label: "Equipe & Membros",
    items: [
      {
        id: "membros",
        title: "Membros Ativos",
        summary: "Colaboradores ativos e atribuição de cargos no Workspace",
        icon: IconUsers,
      },
      {
        id: "convites",
        title: "Convites Pendentes",
        summary: "Links de adesão enviados por e-mail e tokens ativos",
        icon: IconMail,
      },
    ],
  },
  {
    id: "governanca-rbac",
    label: "Governança & RBAC",
    items: [
      {
        id: "papeis",
        title: "Papéis & Cargos",
        summary: "Papéis nativos e criação de cargos customizados",
        icon: IconShieldLock,
      },
      {
        id: "permissoes",
        title: "Matriz de Permissões",
        summary: "Permissões granulares por papel e módulo (slice)",
        icon: IconKey,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "members",
  slug: "equipe",
  aliases: ["members", "rbac"],
  label: "Equipe & RBAC",
  icon: IconUsers,
  category: "core",
  order: 90,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção de equipe...",
  subNav: MEMBERS_SUB_NAV,
};

type BaseRoleType = "owner" | "admin" | "member" | "viewer";

interface MemberItem {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  avatar_url?: string | null;
  role: BaseRoleType;
  custom_role_key?: string | null;
  role_label?: string | null;
  created_at: string;
}

interface InviteItem {
  id: string;
  workspace_id: string;
  invited_by_user_id: string;
  email: string;
  role: BaseRoleType;
  custom_role_key?: string | null;
  status: string;
  token: string;
  expires_at: string;
  accepted_at?: string | null;
  created_at: string;
}

interface RoleDefinitionItem {
  id: string;
  workspace_id: string;
  role_key: string;
  name: string;
  description?: string | null;
  base_role: BaseRoleType;
  is_system: boolean;
  permissions: Record<string, SlicePermissionFlags>;
  members_count: number;
  created_at: string;
  updated_at: string;
}

const BASE_ROLE_OPTIONS: SearchableOption[] = [
  {
    value: "admin",
    label: "Admin (Nível Administrador)",
    subtitle: "Gestão de equipe, integrações, chaves de API e configurações operacionais",
  },
  {
    value: "member",
    label: "Member (Nível Colaborador)",
    subtitle: "Criação e edição nos módulos operacionais liberados na matriz",
  },
  {
    value: "viewer",
    label: "Viewer (Nível Leitura)",
    subtitle: "Consulta e visualização sem permissão de escrita destrutiva",
  },
];

const SLICE_LABELS_FALLBACK: Record<string, string> = {
  ai_chat: "Início (Chat IA)",
  projects: "Projetos",
  dev_tasks: "Tarefas",
  mcp: "Servidor MCP",
  knowledge: "Conhecimento",
  whatsapp: "WhatsApp",
  billing: "Billing & Pix",
  notifications: "Notificações",
  audit: "Auditoria",
  webhooks: "Webhooks",
  apikeys: "Chaves de API",
  members: "Equipe & RBAC",
  storage: "Arquivos & Storage",
  tenant_branding: "Empresa",
  themes: "Aparência",
  design_system: "Design.md & UI",
  profile: "Meu Perfil",
};

export const MembersView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { segments, navigate } = useRouter();

  const activeSubPage = useMemo(() => {
    const sub = (segments[1] || "membros").toLowerCase();
    if (["membros", "convites", "papeis", "permissoes"].includes(sub)) {
      return sub as "membros" | "convites" | "papeis" | "permissoes";
    }
    return "membros";
  }, [segments]);

  const registeredFeatures = useMemo(() => getRegisteredFeatures(), []);
  const allCatalogSlices = useMemo(() => {
    const map = new Map<
      string,
      { id: string; appId: string; appLabel: string; label: string; slug: string; basePath: string }
    >();
    for (const f of registeredFeatures) {
      const appMeta = getAppMetadata(f.appId);
      map.set(f.id, {
        id: f.id,
        appId: f.appId,
        appLabel: appMeta.label,
        label: f.label,
        slug: f.slug,
        basePath: getFeatureBasePath(f),
      });
    }
    for (const [id, label] of Object.entries(SLICE_LABELS_FALLBACK)) {
      if (!map.has(id)) {
        const appId = id === "whatsapp" || id.startsWith("conversa_") ? "conversa" : "core";
        const appMeta = getAppMetadata(appId);
        map.set(id, {
          id,
          appId,
          appLabel: appMeta.label,
          label,
          slug: id,
          basePath: getFeatureBasePath({ appId, slug: id }),
        });
      }
    }
    return Array.from(map.values());
  }, [registeredFeatures]);

  // Estados principais
  const [members, setMembers] = useState<MemberItem[]>([]);
  const [invites, setInvites] = useState<InviteItem[]>([]);
  const [roles, setRoles] = useState<RoleDefinitionItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  // Filtros de Membros
  const [memberTab, setMemberTab] = useState<"all" | "leadership" | "operational" | "viewer">(
    "all"
  );
  const [memberSearch, setMemberSearch] = useState("");
  const [showAddMemberCard, setShowAddMemberCard] = useState(false);
  const [addMode, setAddMode] = useState<"invite" | "direct">("invite");
  const [targetEmail, setTargetEmail] = useState("");
  const [selectedRoleKeyForAdd, setSelectedRoleKeyForAdd] = useState("member");
  const [editingMember, setEditingMember] = useState<MemberItem | null>(null);
  const [editingMemberRoleKey, setEditingMemberRoleKey] = useState("member");

  // Filtros de Convites
  const [inviteSearch, setInviteSearch] = useState("");
  const [showInviteForm, setShowInviteForm] = useState(false);
  const [acceptTokenInput, setAcceptTokenInput] = useState("");
  const [showAcceptTokenCard, setShowAcceptTokenCard] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  // Gestão de Papéis (/equipe/papeis)
  const [roleFilterTab, setRoleFilterTab] = useState<"all" | "system" | "custom">("all");
  const [roleSearch, setRoleSearch] = useState("");
  const [showRoleEditor, setShowRoleEditor] = useState(false);
  const [editingRoleKey, setEditingRoleKey] = useState<string | null>(null);
  const [roleNameInput, setRoleNameInput] = useState("");
  const [roleKeyInput, setRoleKeyInput] = useState("");
  const [roleDescInput, setRoleDescInput] = useState("");
  const [roleBaseInput, setRoleBaseInput] = useState<BaseRoleType>("member");
  const [savingRole, setSavingRole] = useState(false);

  // Matriz de Permissões (/equipe/permissoes)
  const [matrixRoleKey, setMatrixRoleKey] = useState<string>("admin");
  const [matrixAppFilter, setMatrixAppFilter] = useState<string>("all");
  const [matrixSearch, setMatrixSearch] = useState("");
  const [matrixDraft, setMatrixDraft] = useState<Record<string, SlicePermissionFlags>>({});
  const [savingMatrix, setSavingMatrix] = useState(false);

  const loadAllData = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const [membersRes, invitesRes, rolesRes] = await Promise.all([
        AXIOS_INSTANCE.get<MemberItem[] | { items: MemberItem[] }>(
          `/api/v1/workspaces/${activeWorkspace.id}/members`
        ),
        AXIOS_INSTANCE.get<InviteItem[] | { items: InviteItem[] }>(
          `/api/v1/workspaces/${activeWorkspace.id}/invites`
        ).catch(() => ({ data: [] })),
        AXIOS_INSTANCE.get<RoleDefinitionItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/roles`
        ).catch(() => ({ data: [] })),
      ]);

      const mList = Array.isArray(membersRes.data)
        ? membersRes.data
        : (membersRes.data as { items?: MemberItem[] })?.items || [];
      const iList = Array.isArray(invitesRes.data)
        ? invitesRes.data
        : (invitesRes.data as { items?: InviteItem[] })?.items || [];
      const rList = Array.isArray(rolesRes.data) ? rolesRes.data : [];

      setMembers(mList);
      setInvites(iList);
      setRoles(rList);
    } catch (err) {
      console.error("Erro ao carregar dados de Equipe & RBAC:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    loadAllData();
  }, [loadAllData]);

  // Sincroniza quando o Owner salva permissões pelo Drawer de Engrenagem de qualquer slice
  useEffect(() => {
    const handler = () => {
      loadAllData();
    };
    window.addEventListener("softforge:slice-settings-updated", handler);
    return () => window.removeEventListener("softforge:slice-settings-updated", handler);
  }, [loadAllData]);

  // Atualiza rascunho da matriz quando o papel selecionado ou a lista de papéis muda
  useEffect(() => {
    const target = roles.find((r) => r.role_key === matrixRoleKey) || roles[0];
    if (target) {
      if (target.role_key !== matrixRoleKey) {
        setMatrixRoleKey(target.role_key);
      }
      setMatrixDraft(target.permissions || {});
    }
  }, [roles, matrixRoleKey]);

  const roleOptionsForSelect: SearchableOption[] = useMemo(() => {
    if (roles.length === 0) {
      return [
        { value: "admin", label: "Admin (Administrador)", subtitle: "Papel nativo do sistema" },
        { value: "member", label: "Member (Colaborador)", subtitle: "Papel nativo do sistema" },
        { value: "viewer", label: "Viewer (Leitura)", subtitle: "Papel nativo do sistema" },
      ];
    }
    return roles
      .filter((r) => r.role_key !== "owner")
      .map((r) => ({
        value: r.role_key,
        label: r.name,
        subtitle: r.is_system
          ? `Papel nativo (${r.base_role.toUpperCase()})`
          : `Papel customizado · Base ${r.base_role.toUpperCase()}`,
      }));
  }, [roles]);

  const getRoleDisplayName = useCallback(
    (role: string, customKey?: string | null, labelFallback?: string | null) => {
      const key = customKey || role;
      const found = roles.find((r) => r.role_key === key);
      if (found) return found.name;
      if (labelFallback) return labelFallback;
      return role.toUpperCase();
    },
    [roles]
  );

  const handleCopyText = async (text: string, id: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId(null), 1800);
    } catch {
      // Ignore
    }
  };

  // --- Handlers de Membros & Convites ---

  const handleAddOrInviteSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !targetEmail.trim()) return;
    setFeedback(null);

    const matchedRole = roles.find((r) => r.role_key === selectedRoleKeyForAdd);
    const baseRole: BaseRoleType = matchedRole ? matchedRole.base_role : "member";

    try {
      if (addMode === "direct") {
        await AXIOS_INSTANCE.post(`/api/v1/workspaces/${activeWorkspace.id}/members`, {
          email: targetEmail.trim(),
          role: baseRole,
          custom_role_key: selectedRoleKeyForAdd,
        });
        setFeedback({
          type: "success",
          text: `Membro '${targetEmail.trim()}' adicionado diretamente ao Workspace!`,
        });
      } else {
        await AXIOS_INSTANCE.post(`/api/v1/workspaces/${activeWorkspace.id}/invites`, {
          email: targetEmail.trim(),
          role: baseRole,
          custom_role_key: selectedRoleKeyForAdd,
        });
        setFeedback({
          type: "success",
          text: `Convite enviado para '${targetEmail.trim()}' com validade de 7 dias!`,
        });
      }
      setTargetEmail("");
      setShowAddMemberCard(false);
      setShowInviteForm(false);
      await loadAllData();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Não foi possível processar a solicitação.",
      });
    }
  };

  const handleUpdateMemberRole = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !editingMember) return;
    setFeedback(null);

    const matchedRole = roles.find((r) => r.role_key === editingMemberRoleKey);
    const baseRole: BaseRoleType = matchedRole ? matchedRole.base_role : "member";

    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/members/${editingMember.user_id}`,
        {
          role: baseRole,
          custom_role_key: editingMemberRoleKey,
        }
      );
      setFeedback({
        type: "success",
        text: `Papel de ${editingMember.full_name || editingMember.email} atualizado para ${
          matchedRole?.name || editingMemberRoleKey
        }!`,
      });
      setEditingMember(null);
      await loadAllData();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Erro ao atualizar papel do membro.",
      });
    }
  };

  const handleRemoveMember = async (member: MemberItem) => {
    if (!activeWorkspace) return;
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/members/${member.user_id}`
      );
      setFeedback({
        type: "success",
        text: `Membro ${member.email} removido do Workspace.`,
      });
      await loadAllData();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Erro ao remover membro do Workspace.",
      });
    }
  };

  const handleRevokeInvite = async (invite: InviteItem) => {
    if (!activeWorkspace) return;
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/invites/${invite.id}`
      );
      setFeedback({
        type: "success",
        text: `Convite para ${invite.email} revogado com sucesso.`,
      });
      await loadAllData();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Erro ao revogar convite.",
      });
    }
  };

  const handleRenewInvite = async (invite: InviteItem) => {
    if (!activeWorkspace) return;
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.post(`/api/v1/workspaces/${activeWorkspace.id}/invites`, {
        email: invite.email,
        role: invite.role,
        custom_role_key: invite.custom_role_key || invite.role,
      });
      setFeedback({
        type: "success",
        text: `Convite para ${invite.email} renovado por mais 7 dias!`,
      });
      await loadAllData();
    } catch {
      setFeedback({
        type: "error",
        text: "Erro ao renovar o convite.",
      });
    }
  };

  const handleAcceptInviteToken = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!acceptTokenInput.trim()) return;
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.post("/api/v1/workspaces/invites/accept", {
        token: acceptTokenInput.trim(),
      });
      setAcceptTokenInput("");
      setShowAcceptTokenCard(false);
      setFeedback({
        type: "success",
        text: "Convite aceito com sucesso! Você agora faz parte do Workspace.",
      });
      await loadAllData();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Token de convite inválido ou expirado.",
      });
    }
  };

  // --- Handlers de Papéis Customizados (/equipe/papeis) ---

  const openCreateRoleForm = () => {
    setEditingRoleKey(null);
    setRoleNameInput("");
    setRoleKeyInput("");
    setRoleDescInput("");
    setRoleBaseInput("member");
    setShowRoleEditor(true);
  };

  const openEditRoleForm = (role: RoleDefinitionItem) => {
    setEditingRoleKey(role.role_key);
    setRoleNameInput(role.name);
    setRoleKeyInput(role.role_key);
    setRoleDescInput(role.description || "");
    setRoleBaseInput(role.base_role === "owner" ? "admin" : role.base_role);
    setShowRoleEditor(true);
  };

  const handleSaveRole = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !roleNameInput.trim()) return;
    setSavingRole(true);
    setFeedback(null);
    try {
      if (editingRoleKey) {
        await AXIOS_INSTANCE.patch(
          `/api/v1/workspaces/${activeWorkspace.id}/roles/${editingRoleKey}`,
          {
            name: roleNameInput.trim(),
            description: roleDescInput.trim() || null,
            base_role: roleBaseInput,
          }
        );
        setFeedback({
          type: "success",
          text: `Papel '${roleNameInput.trim()}' atualizado com sucesso!`,
        });
      } else {
        const createdRes = await AXIOS_INSTANCE.post<RoleDefinitionItem>(
          `/api/v1/workspaces/${activeWorkspace.id}/roles`,
          {
            name: roleNameInput.trim(),
            role_key: roleKeyInput.trim() ? roleKeyInput.trim().toLowerCase() : undefined,
            description: roleDescInput.trim() || null,
            base_role: roleBaseInput,
          }
        );
        setFeedback({
          type: "success",
          text: `Papel customizado '${createdRes.data.name}' (${createdRes.data.role_key}) criado!`,
        });
      }
      setShowRoleEditor(false);
      await loadAllData();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Erro ao salvar o papel.",
      });
    } finally {
      setSavingRole(false);
    }
  };

  const handleDeleteRole = async (role: RoleDefinitionItem) => {
    if (!activeWorkspace || role.is_system) return;
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/roles/${role.role_key}`
      );
      setFeedback({
        type: "success",
        text: `Papel customizado '${role.name}' excluído.`,
      });
      await loadAllData();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Erro ao excluir papel.",
      });
    }
  };

  // --- Handlers da Matriz de Permissões (/equipe/permissoes) ---

  const activeMatrixRole = useMemo(
    () => roles.find((r) => r.role_key === matrixRoleKey) || roles[0],
    [roles, matrixRoleKey]
  );

  const handleToggleMatrixPerm = (
    sliceId: string,
    permKey: keyof SlicePermissionFlags
  ) => {
    if (!activeMatrixRole || activeMatrixRole.role_key === "owner") return;
    setMatrixDraft((prev) => {
      const current: SlicePermissionFlags = prev[sliceId] || {
        view: true,
        create: false,
        edit: false,
        delete: false,
        manage: false,
      };
      const nextVal = !current[permKey];
      const nextFlags = { ...current, [permKey]: nextVal };
      if (nextVal && permKey !== "view") {
        nextFlags.view = true;
      }
      if (!nextVal && permKey === "view") {
        nextFlags.create = false;
        nextFlags.edit = false;
        nextFlags.delete = false;
        nextFlags.manage = false;
      }
      return { ...prev, [sliceId]: nextFlags };
    });
  };

  const handleSetSlicePresetInMatrix = (
    sliceId: string,
    preset: "full" | "readonly" | "none"
  ) => {
    if (!activeMatrixRole || activeMatrixRole.role_key === "owner") return;
    setMatrixDraft((prev) => ({
      ...prev,
      [sliceId]:
        preset === "full"
          ? { view: true, create: true, edit: true, delete: true, manage: true }
          : preset === "readonly"
            ? { view: true, create: false, edit: false, delete: false, manage: false }
            : { view: false, create: false, edit: false, delete: false, manage: false },
    }));
  };

  const handleSaveMatrix = async () => {
    if (!activeWorkspace || !activeMatrixRole || activeMatrixRole.role_key === "owner") return;
    setSavingMatrix(true);
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/roles/${activeMatrixRole.role_key}`,
        {
          permissions: matrixDraft,
        }
      );
      setFeedback({
        type: "success",
        text: `Matriz de permissões do papel '${activeMatrixRole.name}' salva e sincronizada com os Slices!`,
      });
      await loadAllData();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Erro ao salvar matriz de permissões.",
      });
    } finally {
      setSavingMatrix(false);
    }
  };

  // --- Listas Filtradas ---

  const filteredMembers = useMemo(() => {
    const q = memberSearch.trim().toLowerCase();
    return members.filter((m) => {
      if (memberTab === "leadership" && m.role !== "owner" && m.role !== "admin") return false;
      if (memberTab === "operational" && m.role !== "member") return false;
      if (memberTab === "viewer" && m.role !== "viewer") return false;
      if (!q) return true;
      const roleTitle = getRoleDisplayName(m.role, m.custom_role_key, m.role_label).toLowerCase();
      return (
        (m.full_name || "").toLowerCase().includes(q) ||
        m.email.toLowerCase().includes(q) ||
        roleTitle.includes(q)
      );
    });
  }, [members, memberTab, memberSearch, getRoleDisplayName]);

  const filteredInvites = useMemo(() => {
    const q = inviteSearch.trim().toLowerCase();
    if (!q) return invites;
    return invites.filter(
      (i) =>
        i.email.toLowerCase().includes(q) ||
        i.role.toLowerCase().includes(q) ||
        (i.custom_role_key || "").toLowerCase().includes(q)
    );
  }, [invites, inviteSearch]);

  const filteredRoles = useMemo(() => {
    const q = roleSearch.trim().toLowerCase();
    return roles.filter((r) => {
      if (roleFilterTab === "system" && !r.is_system) return false;
      if (roleFilterTab === "custom" && r.is_system) return false;
      if (!q) return true;
      return (
        r.name.toLowerCase().includes(q) ||
        r.role_key.toLowerCase().includes(q) ||
        (r.description || "").toLowerCase().includes(q)
      );
    });
  }, [roles, roleFilterTab, roleSearch]);

  const filteredSlicesForMatrix = useMemo(() => {
    const q = matrixSearch.trim().toLowerCase();
    return allCatalogSlices.filter((s) => {
      if (matrixAppFilter !== "all" && s.appId !== matrixAppFilter) return false;
      if (!q) return true;
      return (
        s.label.toLowerCase().includes(q) ||
        s.appLabel.toLowerCase().includes(q) ||
        s.id.toLowerCase().includes(q) ||
        s.slug.toLowerCase().includes(q)
      );
    });
  }, [allCatalogSlices, matrixAppFilter, matrixSearch]);

  return (
    <div className="space-y-6">
      {/* Banner de Feedback Operacional */}
      {feedback && (
        <div
          className={`rounded-lg border px-4 py-3 text-xs flex items-center justify-between gap-3 shadow-2xs ${
            feedback.type === "success"
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "border-destructive/40 bg-destructive/10 text-destructive"
          }`}
        >
          <span className="font-medium">{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="opacity-70 hover:opacity-100"
          >
            <IconX size={14} />
          </button>
        </div>
      )}

      {/* ==========================================================================
          SUB-PÁGINA 1: /equipe/membros (Membros Ativos)
         ========================================================================== */}
      {activeSubPage === "membros" && (
        <>
          <ListingHeader
            title="Membros da Equipe"
            subtitle="Colaboradores ativos e atribuição de papéis no Workspace."
            primaryActionLabel="Adicionar ou Convidar"
            primaryActionIcon={<IconUserPlus size={15} stroke={2} />}
            onPrimaryAction={() => setShowAddMemberCard((v) => !v)}
          />

          {showAddMemberCard && (
            <Card className="border-primary/40 bg-card shadow-xs">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm sm:text-base font-bold">
                  Adicionar Colaborador ou Enviar Convite
                </CardTitle>
                <CardDescription className="text-xs">
                  Convide por link seguro de 7 dias ou vincule diretamente uma conta existente.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleAddOrInviteSubmit} className="space-y-4">
                  <div className="flex flex-wrap gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant={addMode === "invite" ? "default" : "outline"}
                      onClick={() => setAddMode("invite")}
                      className="h-8 text-xs gap-1.5"
                    >
                      <IconMail size={14} />
                      <span>Enviar Convite por E-mail (7 dias)</span>
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant={addMode === "direct" ? "default" : "outline"}
                      onClick={() => setAddMode("direct")}
                      className="h-8 text-xs gap-1.5"
                    >
                      <IconUserCheck size={14} />
                      <span>Vincular Usuário Já Cadastrado</span>
                    </Button>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        E-mail Corporativo
                      </label>
                      <ClearableInput
                        type="email"
                        required
                        placeholder="colaborador@empresa.com"
                        value={targetEmail}
                        onChange={(e) => setTargetEmail(e.target.value)}
                        onClear={() => setTargetEmail("")}
                        className="h-8 text-xs"
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Papel / Cargo RBAC (Nativo ou Customizado)
                      </label>
                      <SearchableSelect
                        options={roleOptionsForSelect}
                        value={selectedRoleKeyForAdd}
                        onChange={(val: string) => setSelectedRoleKeyForAdd(val || "member")}
                        placeholder="Selecionar papel..."
                      />
                    </div>
                  </div>

                  <div className="flex items-center gap-2 pt-1">
                    <Button type="submit" size="sm" className="h-8 text-xs gap-1.5">
                      <IconCheck size={14} />
                      <span>
                        {addMode === "invite" ? "Despachar Convite" : "Adicionar Membro"}
                      </span>
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setShowAddMemberCard(false)}
                      className="h-8 text-xs"
                    >
                      Cancelar
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          )}

          {editingMember && (
            <Card className="border-primary/40 bg-card shadow-xs">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm sm:text-base font-bold">
                  Alterar Papel RBAC de {editingMember.full_name || editingMember.email}
                </CardTitle>
                <CardDescription className="text-xs">
                  Selecione um papel nativo ou customizado para atualizar as permissões deste membro.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleUpdateMemberRole} className="space-y-4 max-w-xl">
                  <SearchableSelect
                    options={roleOptionsForSelect}
                    value={editingMemberRoleKey}
                    onChange={(val: string) => setEditingMemberRoleKey(val || "member")}
                    placeholder="Selecionar novo papel..."
                  />
                  <div className="flex items-center gap-2">
                    <Button type="submit" size="sm" className="h-8 text-xs gap-1.5">
                      <IconCheck size={14} />
                      <span>Salvar Novo Papel</span>
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setEditingMember(null)}
                      className="h-8 text-xs"
                    >
                      Cancelar
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          )}

          <ListingFilters
            tabs={[
              { id: "all", label: "Todos", count: members.length },
              {
                id: "leadership",
                label: "Owners & Admins",
                count: members.filter((m) => m.role === "owner" || m.role === "admin").length,
              },
              {
                id: "operational",
                label: "Operacionais",
                count: members.filter((m) => m.role === "member").length,
              },
              {
                id: "viewer",
                label: "Leitura",
                count: members.filter((m) => m.role === "viewer").length,
              },
            ]}
            activeTab={memberTab}
            onTabChange={(id) =>
              setMemberTab(id as "all" | "leadership" | "operational" | "viewer")
            }
            searchValue={memberSearch}
            onSearchChange={setMemberSearch}
            searchPlaceholder="Buscar por nome, e-mail ou papel..."
            kebabMenu={
              <ActionMenu title="Ações globais de membros">
                <ActionMenuItem
                  icon={<IconRefresh size={14} />}
                  label="Atualizar Lista de Membros"
                  onClick={loadAllData}
                />
                <ActionMenuItem
                  icon={<IconShieldLock size={14} />}
                  label="Gerenciar Papéis & Cargos"
                  onClick={() => navigate("/equipe/papeis")}
                />
                <ActionMenuItem
                  icon={<IconKey size={14} />}
                  label="Abrir Matriz de Permissões"
                  onClick={() => navigate("/equipe/permissoes")}
                />
              </ActionMenu>
            }
          />

          <DataTableCard
            pagination={{
              page: 1,
              pageSize: Math.max(filteredMembers.length, 10),
              totalItems: filteredMembers.length,
            }}
          >
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="w-12 py-2.5 px-3 text-center">Ações</th>
                  <th className="py-2.5 px-4">Colaborador</th>
                  <th className="py-2.5 px-4">E-mail</th>
                  <th className="py-2.5 px-4">Papel / Cargo Atribuído</th>
                  <th className="py-2.5 px-4">Nível Base</th>
                  <th className="py-2.5 px-4">Ingresso</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-xs">
                {filteredMembers.map((m, idx) => {
                  const isOwnerMember = m.role === "owner";
                  const roleTitle = getRoleDisplayName(
                    m.role,
                    m.custom_role_key,
                    m.role_label
                  );
                  return (
                    <tr
                      key={m.id}
                      className={`${
                        idx % 2 === 1 ? "bg-muted/20" : "bg-card"
                      } hover:bg-muted/50 transition-colors`}
                    >
                      <td className="w-12 py-2.5 px-3 text-center">
                        <ActionMenu title={`Ações para ${m.full_name || m.email}`}>
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            label="Alterar Papel / Cargo"
                            disabled={isOwnerMember}
                            onClick={() => {
                              setEditingMember(m);
                              setEditingMemberRoleKey(m.custom_role_key || m.role);
                            }}
                          />
                          <ActionMenuItem
                            icon={<IconCopy size={14} />}
                            label={
                              copiedId === m.id ? "E-mail Copiado!" : "Copiar E-mail"
                            }
                            onClick={() => handleCopyText(m.email, m.id)}
                          />
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            label="Remover do Workspace"
                            variant="danger"
                            disabled={isOwnerMember}
                            onClick={() => handleRemoveMember(m)}
                          />
                        </ActionMenu>
                      </td>
                      <td className="py-2.5 px-4 font-semibold text-foreground">
                        {m.full_name || "Membro da Equipe"}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-muted-foreground">
                        {m.email}
                      </td>
                      <td className="py-2.5 px-4">
                        <span className="font-semibold text-foreground">{roleTitle}</span>
                        {m.custom_role_key &&
                          m.custom_role_key !== m.role && (
                            <span className="ml-1.5 font-mono text-[11px] text-primary">
                              ({m.custom_role_key})
                            </span>
                          )}
                      </td>
                      <td className="py-2.5 px-4 font-mono uppercase text-[11px] text-muted-foreground">
                        {m.role}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-muted-foreground">
                        {new Date(m.created_at).toLocaleDateString("pt-BR")}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>

            {filteredMembers.length === 0 && !loading && (
              <EmptyState
                title="Nenhum membro encontrado para este filtro"
                description="Limpe a busca ou convide novos colaboradores para o Workspace."
                actionLabel="Convidar Membro"
                onAction={() => setShowAddMemberCard(true)}
              />
            )}
          </DataTableCard>
        </>
      )}

      {/* ==========================================================================
          SUB-PÁGINA 2: /equipe/convites (Convites Pendentes)
         ========================================================================== */}
      {activeSubPage === "convites" && (
        <>
          <ListingHeader
            title="Convites Pendentes"
            subtitle="Tokens de adesão enviados e controle de expiração."
            primaryActionLabel="Novo Convite"
            primaryActionIcon={<IconMail size={15} stroke={2} />}
            onPrimaryAction={() => setShowInviteForm((v) => !v)}
            actions={
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setShowAcceptTokenCard((v) => !v)}
                className="h-8 text-xs gap-1.5"
              >
                <IconKey size={14} />
                <span>Usar Token Recebido</span>
              </Button>
            }
          />

          {showInviteForm && (
            <Card className="border-primary/40 bg-card shadow-xs">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm sm:text-base font-bold">
                  Emitir Novo Convite de Equipe
                </CardTitle>
                <CardDescription className="text-xs">
                  Gera um token criptográfico válido por 7 dias e despacha e-mail via Arq Worker.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form
                  onSubmit={(e) => {
                    setAddMode("invite");
                    handleAddOrInviteSubmit(e);
                  }}
                  className="space-y-4"
                >
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        E-mail do Convidado
                      </label>
                      <ClearableInput
                        type="email"
                        required
                        placeholder="convidado@empresa.com"
                        value={targetEmail}
                        onChange={(e) => setTargetEmail(e.target.value)}
                        onClear={() => setTargetEmail("")}
                        className="h-8 text-xs"
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Papel Proposto ao Ingressar
                      </label>
                      <SearchableSelect
                        options={roleOptionsForSelect}
                        value={selectedRoleKeyForAdd}
                        onChange={(val: string) => setSelectedRoleKeyForAdd(val || "member")}
                        placeholder="Selecionar papel..."
                      />
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <Button type="submit" size="sm" className="h-8 text-xs gap-1.5">
                      <IconCheck size={14} />
                      <span>Emitir Convite</span>
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setShowInviteForm(false)}
                      className="h-8 text-xs"
                    >
                      Cancelar
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          )}

          {showAcceptTokenCard && (
            <Card className="border-border bg-card shadow-xs">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm sm:text-base font-bold">
                  Ingressar com Token de Convite
                </CardTitle>
                <CardDescription className="text-xs">
                  Cole abaixo o token recebido para vincular sua conta imediatamente.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleAcceptInviteToken} className="flex gap-2 max-w-xl">
                  <ClearableInput
                    placeholder="Cole o token do convite..."
                    value={acceptTokenInput}
                    onChange={(e) => setAcceptTokenInput(e.target.value)}
                    onClear={() => setAcceptTokenInput("")}
                    containerClassName="flex-1"
                    className="h-8 text-xs font-mono"
                  />
                  <Button type="submit" size="sm" className="h-8 text-xs">
                    Aceitar Token
                  </Button>
                </form>
              </CardContent>
            </Card>
          )}

          <ListingFilters
            tabs={[{ id: "pending", label: "Pendentes", count: invites.length }]}
            activeTab="pending"
            searchValue={inviteSearch}
            onSearchChange={setInviteSearch}
            searchPlaceholder="Filtrar por e-mail ou papel..."
            kebabMenu={
              <ActionMenu title="Ações de convites">
                <ActionMenuItem
                  icon={<IconRefresh size={14} />}
                  label="Atualizar Convites"
                  onClick={loadAllData}
                />
              </ActionMenu>
            }
          />

          <DataTableCard
            pagination={{
              page: 1,
              pageSize: Math.max(filteredInvites.length, 10),
              totalItems: filteredInvites.length,
            }}
          >
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="w-12 py-2.5 px-3 text-center">Ações</th>
                  <th className="py-2.5 px-4">E-mail Convidado</th>
                  <th className="py-2.5 px-4">Papel Proposto</th>
                  <th className="py-2.5 px-4">Token de Adesão</th>
                  <th className="py-2.5 px-4">Expira em</th>
                  <th className="py-2.5 px-4">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-xs">
                {filteredInvites.map((inv, idx) => (
                  <tr
                    key={inv.id}
                    className={`${
                      idx % 2 === 1 ? "bg-muted/20" : "bg-card"
                    } hover:bg-muted/50 transition-colors`}
                  >
                    <td className="w-12 py-2.5 px-3 text-center">
                      <ActionMenu title={`Ações do convite ${inv.email}`}>
                        <ActionMenuItem
                          icon={<IconCopy size={14} />}
                          label={
                            copiedId === inv.id ? "Token Copiado!" : "Copiar Token de Adesão"
                          }
                          onClick={() => handleCopyText(inv.token, inv.id)}
                        />
                        <ActionMenuItem
                          icon={<IconRefresh size={14} />}
                          label="Renovar por +7 Dias"
                          onClick={() => handleRenewInvite(inv)}
                        />
                        <ActionMenuSeparator />
                        <ActionMenuItem
                          icon={<IconTrash size={14} />}
                          label="Revogar Convite"
                          variant="danger"
                          onClick={() => handleRevokeInvite(inv)}
                        />
                      </ActionMenu>
                    </td>
                    <td className="py-2.5 px-4 font-semibold text-foreground">{inv.email}</td>
                    <td className="py-2.5 px-4">
                      {getRoleDisplayName(inv.role, inv.custom_role_key)}
                    </td>
                    <td className="py-2.5 px-4 font-mono text-[11px] text-primary">
                      {inv.token.slice(0, 14)}...
                    </td>
                    <td className="py-2.5 px-4 font-mono text-muted-foreground">
                      {new Date(inv.expires_at).toLocaleDateString("pt-BR")}
                    </td>
                    <td className="py-2.5 px-4 font-mono uppercase text-[11px] text-amber-600 dark:text-amber-400 font-semibold">
                      {inv.status}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            {filteredInvites.length === 0 && !loading && (
              <EmptyState
                title="Nenhum convite pendente no momento"
                description="Envie um novo convite por e-mail para adicionar membros à equipe."
                actionLabel="Emitir Novo Convite"
                onAction={() => setShowInviteForm(true)}
              />
            )}
          </DataTableCard>
        </>
      )}

      {/* ==========================================================================
          SUB-PÁGINA 3: /equipe/papeis (Papéis & Cargos)
         ========================================================================== */}
      {activeSubPage === "papeis" && (
        <>
          <ListingHeader
            title="Papéis & Cargos (RBAC)"
            subtitle="Papéis nativos e criação de cargos customizados por Workspace."
            primaryActionLabel="Novo Papel Customizado"
            primaryActionIcon={<IconPlus size={15} stroke={2} />}
            onPrimaryAction={openCreateRoleForm}
          />

          {showRoleEditor && (
            <Card className="border-primary/40 bg-card shadow-xs">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm sm:text-base font-bold">
                  {editingRoleKey
                    ? `Editar Papel (${editingRoleKey})`
                    : "Criar Novo Papel Customizado no Workspace"}
                </CardTitle>
                <CardDescription className="text-xs">
                  Defina o nome, identificador, nível hierárquico base e configure em seguida sua
                  matriz de permissões por módulo.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleSaveRole} className="space-y-4">
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Nome do Papel / Cargo
                      </label>
                      <ClearableInput
                        required
                        placeholder="Ex: Gestor Financeiro, Operador IA..."
                        value={roleNameInput}
                        onChange={(e) => setRoleNameInput(e.target.value)}
                        onClear={() => setRoleNameInput("")}
                        className="h-8 text-xs"
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Identificador Técnico (Slug)
                      </label>
                      <ClearableInput
                        disabled={Boolean(editingRoleKey)}
                        placeholder="Ex: financeiro (opcional)"
                        value={roleKeyInput}
                        onChange={(e) => setRoleKeyInput(e.target.value)}
                        onClear={() => setRoleKeyInput("")}
                        className="h-8 text-xs font-mono"
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Nível Hierárquico Base (Fallback API)
                      </label>
                      <SearchableSelect
                        options={BASE_ROLE_OPTIONS}
                        value={roleBaseInput}
                        onChange={(val: string) =>
                          setRoleBaseInput((val as BaseRoleType) || "member")
                        }
                        placeholder="Selecionar nível base..."
                      />
                    </div>
                  </div>

                  <div className="space-y-1">
                    <label className="text-xs font-normal text-muted-foreground">
                      Descrição & Escopo de Atuação
                    </label>
                    <ClearableInput
                      placeholder="Descreva as responsabilidades deste papel dentro do Workspace..."
                      value={roleDescInput}
                      onChange={(e) => setRoleDescInput(e.target.value)}
                      onClear={() => setRoleDescInput("")}
                      className="h-8 text-xs"
                    />
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      type="submit"
                      size="sm"
                      disabled={savingRole}
                      className="h-8 text-xs gap-1.5"
                    >
                      <IconCheck size={14} />
                      <span>{savingRole ? "Salvando..." : "Salvar Papel"}</span>
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setShowRoleEditor(false)}
                      className="h-8 text-xs"
                    >
                      Cancelar
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>
          )}

          <ListingFilters
            tabs={[
              { id: "all", label: "Todos os Papéis", count: roles.length },
              {
                id: "system",
                label: "Nativos do Sistema",
                count: roles.filter((r) => r.is_system).length,
              },
              {
                id: "custom",
                label: "Customizados",
                count: roles.filter((r) => !r.is_system).length,
              },
            ]}
            activeTab={roleFilterTab}
            onTabChange={(id) => setRoleFilterTab(id as "all" | "system" | "custom")}
            searchValue={roleSearch}
            onSearchChange={setRoleSearch}
            searchPlaceholder="Buscar papel por nome ou descrição..."
            kebabMenu={
              <ActionMenu title="Ações de papéis">
                <ActionMenuItem
                  icon={<IconKey size={14} />}
                  label="Abrir Matriz de Permissões"
                  onClick={() => navigate("/equipe/permissoes")}
                />
                <ActionMenuItem
                  icon={<IconRefresh size={14} />}
                  label="Recarregar Papéis"
                  onClick={loadAllData}
                />
              </ActionMenu>
            }
          />

          <DataTableCard
            pagination={{
              page: 1,
              pageSize: Math.max(filteredRoles.length, 10),
              totalItems: filteredRoles.length,
            }}
          >
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="w-12 py-2.5 px-3 text-center">Ações</th>
                  <th className="py-2.5 px-4">Papel / Cargo</th>
                  <th className="py-2.5 px-4">Key</th>
                  <th className="py-2.5 px-4">Tipo & Nível Base</th>
                  <th className="py-2.5 px-4">Descrição de Escopo</th>
                  <th className="py-2.5 px-4 text-center">Membros</th>
                  <th className="py-2.5 px-4 text-center">Slices Ativos</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-xs">
                {filteredRoles.map((r, idx) => {
                  const enabledSlicesCount = Object.values(r.permissions || {}).filter(
                    (p) => p.view
                  ).length;
                  return (
                    <tr
                      key={r.id}
                      className={`${
                        idx % 2 === 1 ? "bg-muted/20" : "bg-card"
                      } hover:bg-muted/50 transition-colors`}
                    >
                      <td className="w-12 py-2.5 px-3 text-center">
                        <ActionMenu title={`Ações do papel ${r.name}`}>
                          <ActionMenuItem
                            icon={<IconKey size={14} />}
                            label="Configurar Permissões na Matriz"
                            onClick={() => {
                              setMatrixRoleKey(r.role_key);
                              navigate("/equipe/permissoes");
                            }}
                          />
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            label="Editar Nome e Descrição"
                            onClick={() => openEditRoleForm(r)}
                          />
                          {!r.is_system && (
                            <>
                              <ActionMenuSeparator />
                              <ActionMenuItem
                                icon={<IconTrash size={14} />}
                                label="Excluir Papel Customizado"
                                variant="danger"
                                onClick={() => handleDeleteRole(r)}
                              />
                            </>
                          )}
                        </ActionMenu>
                      </td>
                      <td className="py-2.5 px-4 font-semibold text-foreground">
                        <div className="flex items-center gap-1.5">
                          <span>{r.name}</span>
                          {r.role_key === "owner" && (
                            <IconLock
                              size={13}
                              className="text-muted-foreground"
                              title="Papel Owner possui acesso total"
                            />
                          )}
                        </div>
                      </td>
                      <td className="py-2.5 px-4 font-mono text-primary font-semibold">
                        {r.role_key}
                      </td>
                      <td className="py-2.5 px-4 font-mono text-[11px] text-muted-foreground">
                        {r.is_system ? "Nativo" : "Customizado"} · Base:{" "}
                        <strong className="uppercase text-foreground">{r.base_role}</strong>
                      </td>
                      <td className="py-2.5 px-4 text-muted-foreground max-w-md">
                        {r.description || "Sem descrição cadastrada."}
                      </td>
                      <td className="py-2.5 px-4 text-center font-mono font-semibold text-foreground">
                        {r.members_count}
                      </td>
                      <td className="py-2.5 px-4 text-center font-mono text-primary font-semibold">
                        {enabledSlicesCount}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>

            {filteredRoles.length === 0 && !loading && (
              <EmptyState
                title="Nenhum papel encontrado para este filtro"
                description="Crie um papel customizado para definir permissões sob medida por área."
                actionLabel="Novo Papel Customizado"
                onAction={openCreateRoleForm}
              />
            )}
          </DataTableCard>
        </>
      )}

      {/* ==========================================================================
          SUB-PÁGINA 4: /equipe/permissoes (Matriz de Permissões por Slice)
         ========================================================================== */}
      {activeSubPage === "permissoes" && (
        <>
          <PageHeader
            title="Matriz de Permissões (RBAC)"
            subtitle="Permissões granulares por papel e slice no Workspace."
            actions={
              <Button
                type="button"
                size="sm"
                disabled={
                  savingMatrix || !activeMatrixRole || activeMatrixRole.role_key === "owner"
                }
                onClick={handleSaveMatrix}
                className="h-8 text-xs gap-1.5 shadow-2xs"
              >
                <IconCheck size={15} stroke={2} />
                <span>
                  {savingMatrix ? "Salvando Matriz..." : "Salvar Matriz do Papel"}
                </span>
              </Button>
            }
          />

          <ListingFilters
            tabs={roles.map((r) => ({
              id: r.role_key,
              label: r.name.split(" (")[0],
              count: r.members_count,
            }))}
            activeTab={activeMatrixRole?.role_key || "admin"}
            onTabChange={(id) => setMatrixRoleKey(id)}
            searchValue={matrixSearch}
            onSearchChange={setMatrixSearch}
            searchPlaceholder="Filtrar app ou slice..."
            rightSlot={
              <select
                value={matrixAppFilter}
                onChange={(e) => setMatrixAppFilter(e.target.value)}
                aria-label="Filtrar slices por aplicativo"
                className="h-8 rounded-md border border-border bg-background px-2.5 text-xs font-medium text-foreground shadow-2xs focus:outline-none focus:ring-1 focus:ring-primary"
              >
                <option value="all">Todos os Apps</option>
                <option value="core">App: SoftForge</option>
                <option value="conversa">App: Conversa</option>
              </select>
            }
            kebabMenu={
              <ActionMenu title="Ações da matriz de permissões">
                <ActionMenuItem
                  icon={<IconPlus size={14} />}
                  label="Criar Novo Papel Customizado"
                  onClick={() => {
                    navigate("/equipe/papeis");
                    openCreateRoleForm();
                  }}
                />
                <ActionMenuItem
                  icon={<IconRefresh size={14} />}
                  label="Recarregar Matriz do Servidor"
                  onClick={loadAllData}
                />
              </ActionMenu>
            }
          />

          {activeMatrixRole && (
            <div className="rounded-lg border border-border bg-muted/20 px-4 py-2.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs">
              <div className="space-y-0.5">
                <span className="font-semibold text-foreground">
                  Editando Papel: {activeMatrixRole.name} ({activeMatrixRole.role_key})
                </span>
                <p className="text-[11px] text-muted-foreground">
                  {activeMatrixRole.role_key === "owner"
                    ? "O papel Owner possui acesso total e irrestrito a 100% dos slices e configurações do Workspace."
                    : activeMatrixRole.description ||
                      "Marque abaixo quais ações este papel pode executar em cada módulo (slice) do sistema."}
                </p>
              </div>
              <span className="font-mono text-[11px] text-muted-foreground shrink-0">
                Nível Base: <strong className="uppercase">{activeMatrixRole.base_role}</strong>
              </span>
            </div>
          )}

          <DataTableCard
            pagination={{
              page: 1,
              pageSize: Math.max(filteredSlicesForMatrix.length, 20),
              totalItems: filteredSlicesForMatrix.length,
            }}
          >
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/40 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">
                  <th className="w-12 py-2.5 px-3 text-center">Ações</th>
                  <th className="py-2.5 px-4">Módulo / Slice</th>
                  <th className="py-2.5 px-3 text-center">Visualizar (View)</th>
                  <th className="py-2.5 px-3 text-center">Criar (Create)</th>
                  <th className="py-2.5 px-3 text-center">Editar (Edit)</th>
                  <th className="py-2.5 px-3 text-center">Excluir (Delete)</th>
                  <th className="py-2.5 px-3 text-center">Gerir (Manage)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border text-xs">
                {filteredSlicesForMatrix.map((slice, idx) => {
                  const isOwnerSelected = activeMatrixRole?.role_key === "owner";
                  const perms: SlicePermissionFlags = isOwnerSelected
                    ? { view: true, create: true, edit: true, delete: true, manage: true }
                    : matrixDraft[slice.id] || {
                        view: true,
                        create: false,
                        edit: false,
                        delete: false,
                        manage: false,
                      };

                  return (
                    <tr
                      key={slice.id}
                      className={`${
                        idx % 2 === 1 ? "bg-muted/20" : "bg-card"
                      } hover:bg-muted/50 transition-colors`}
                    >
                      <td className="w-12 py-2.5 px-3 text-center">
                        <ActionMenu title={`Atalhos para ${slice.label}`}>
                          <ActionMenuItem
                            icon={<IconShieldCheck size={14} />}
                            label="Liberar Acesso Total no Slice"
                            disabled={isOwnerSelected}
                            onClick={() => handleSetSlicePresetInMatrix(slice.id, "full")}
                          />
                          <ActionMenuItem
                            icon={<IconUsers size={14} />}
                            label="Definir Somente Leitura"
                            disabled={isOwnerSelected}
                            onClick={() => handleSetSlicePresetInMatrix(slice.id, "readonly")}
                          />
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconLock size={14} />}
                            label="Bloquear Acesso ao Slice"
                            variant="danger"
                            disabled={isOwnerSelected}
                            onClick={() => handleSetSlicePresetInMatrix(slice.id, "none")}
                          />
                        </ActionMenu>
                      </td>
                      <td className="py-2.5 px-4">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-foreground">{slice.label}</span>
                          <span className="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">
                            [{slice.appLabel}]
                          </span>
                        </div>
                        <div className="font-mono text-[10px] text-muted-foreground">
                          slice: {slice.id} · {slice.basePath}
                        </div>
                      </td>
                      {(
                        ["view", "create", "edit", "delete", "manage"] as Array<
                          keyof SlicePermissionFlags
                        >
                      ).map((permKey) => (
                        <td key={permKey} className="py-2.5 px-3 text-center">
                          <input
                            type="checkbox"
                            checked={Boolean(perms[permKey])}
                            disabled={isOwnerSelected}
                            onChange={() => handleToggleMatrixPerm(slice.id, permKey)}
                            aria-label={`${slice.label} - ${permKey}`}
                            className="h-4 w-4 rounded border-border text-primary focus:ring-primary cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed accent-primary"
                          />
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </DataTableCard>
        </>
      )}
    </div>
  );
};

export default MembersView;
