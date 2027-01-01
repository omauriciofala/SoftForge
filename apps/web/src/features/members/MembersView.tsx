import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconCheck,
  IconCopy,
  IconEdit,
  IconExternalLink,
  IconKey,
  IconLock,
  IconMail,
  IconPlus,
  IconRefresh,
  IconShieldCheck,
  IconShieldLock,
  IconSparkles,
  IconTrash,
  IconUserCheck,
  IconUserPlus,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { generateSecurePassword } from "@/lib/url-safety";
import { useIsMobile } from "@/core/mobile/useIsMobile";
import { useRouter } from "@/core/router";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, ListingHeader, PageHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import type { SlicePermissionFlags } from "@/components/ui/slice-settings-drawer";
import { Switch } from "@/components/ui/switch";
import {
  getAppMetadata,
  getFeatureBasePath,
  getRegisteredApps,
  getRegisteredFeatures,
  parseAppRouteSegments,
} from "@/features/registry";
import {
  ACCESS_SCOPE_LABELS,
  type AccessScope,
  getAccessScope,
  getAccessScopeModules,
} from "@/features/workspaces/accessScope";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { PersonFormModal } from "@/features/pessoas_todas/components/PersonFormModal";
import { MembersMobileList } from "./MembersMobileList";

export { MEMBERS_SUB_NAV, FEATURE_META } from "./meta";

type BaseRoleType = "owner" | "admin" | "member" | "viewer";
type SelectableScope = Exclude<AccessScope, "custom">;

interface MemberItem {
  id: string;
  user_id: string;
  email: string;
  full_name: string;
  avatar_url?: string | null;
  role: BaseRoleType;
  custom_role_key?: string | null;
  role_label?: string | null;
  allowed_modules?: string[] | null;
  person_id?: string | null;
  person_code?: number | null;
  person_name?: string | null;
  person_status?: string | null;
  person_is_trashed?: boolean;
  access_suspended?: boolean;
  user_created?: boolean;
  created_at: string;
}

interface InviteItem {
  id: string;
  workspace_id: string;
  invited_by_user_id: string;
  person_id?: string | null;
  person_code?: number | null;
  person_name?: string | null;
  email: string;
  role: BaseRoleType;
  custom_role_key?: string | null;
  allowed_modules?: string[] | null;
  status: string;
  token: string;
  expires_at: string;
  accepted_at?: string | null;
  created_at: string;
}

function formatMemberAccessScope(member: Pick<MemberItem, "role" | "allowed_modules">): string {
  const scope = getAccessScope(member);
  return scope === "custom"
    ? (member.allowed_modules ?? []).join(", ")
    : ACCESS_SCOPE_LABELS[scope];
}

const AccessScopeSelect: React.FC<{
  id: string;
  value: AccessScope;
  ownerOnly: boolean;
  /** Mostra a opção de manter uma lista que esta tela não monta. */
  customLabel?: string;
  onChange: (scope: AccessScope) => void;
}> = ({ id, value, ownerOnly, customLabel, onChange }) => (
  <select
    id={id}
    value={ownerOnly ? "full" : value}
    disabled={ownerOnly}
    onChange={(e) => onChange(e.target.value as AccessScope)}
    className="w-full h-11 md:h-8 rounded-md border border-input bg-background px-2.5 text-base md:text-xs disabled:opacity-50"
  >
    {(Object.keys(ACCESS_SCOPE_LABELS) as SelectableScope[]).map((scope) => (
      <option key={scope} value={scope}>
        {ACCESS_SCOPE_LABELS[scope]}
      </option>
    ))}
    {customLabel && <option value="custom">{customLabel}</option>}
  </select>
);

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

interface PersonDirectoryOption {
  id: string;
  code: number;
  name: string;
  slug?: string;
  doc_num?: string | null;
  person_type: string;
  status: string;
  ct_main_email?: string | null;
  ct_whatsapp_phone?: string | null;
  is_employee?: boolean;
  is_user?: boolean;
  user_id?: string | null;
}

const BASE_ROLE_OPTIONS: SearchableOption[] = [
  {
    value: "admin",
    label: "Admin (Nível Administrador)",
    subtitle: "Gestão de usuários, integrações, chaves de API e configurações operacionais",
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
  ai_chat: "Assistente IA",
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
  members: "Usuários & RBAC",
  storage: "Arquivos & Storage",
  tenant_branding: "Empresa",
  themes: "Aparência",
  design_system: "Design.md & UI",
  profile: "Meu Perfil",
};

export const MembersView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { pathname, segments, search, navigate } = useRouter();
  const isMobile = useIsMobile();
  const memberFormRef = useRef<HTMLDivElement>(null);

  const activeSubPage = useMemo(() => {
    const parsed = parseAppRouteSegments(segments);
    const sub = (parsed.subSegment || segments[segments.length - 1] || "membros").toLowerCase();
    if (["membros", "convites", "papeis", "permissoes"].includes(sub)) {
      return sub as "membros" | "convites" | "papeis" | "permissoes";
    }
    return "membros";
  }, [segments]);

  const registeredFeatures = useMemo(() => getRegisteredFeatures(), []);
  const registeredApps = useMemo(
    () => getRegisteredApps(registeredFeatures),
    [registeredFeatures]
  );

  const appFilterOptions = useMemo<SearchableOption[]>(
    () => [
      { value: "all", label: "Todos os Apps" },
      ...registeredApps.map((app) => ({
        value: app.id,
        label: `App: ${app.label}`,
      })),
    ],
    [registeredApps]
  );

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
        const appId =
          id === "members"
            ? "pessoas"
            : id === "whatsapp" || id.startsWith("conversa_")
              ? "conversa"
              : "core";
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
  const [personsList, setPersonsList] = useState<PersonDirectoryOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  // Filtros e criação de Usuários (/pes/usuarios/membros)
  const [memberTab, setMemberTab] = useState<
    "all" | "leadership" | "operational" | "viewer" | "suspended"
  >("all");
  const [memberSearch, setMemberSearch] = useState("");
  const [showAddMemberCard, setShowAddMemberCard] = useState(false);
  const [personSourceMode, setPersonSourceMode] = useState<"existing" | "quick">("existing");
  const [selectedPersonId, setSelectedPersonId] = useState<string>("");
  const [quickPersonName, setQuickPersonName] = useState("");
  const [quickPersonDoc, setQuickPersonDoc] = useState("");
  const [quickPersonWhatsapp, setQuickPersonWhatsapp] = useState("");
  const [quickPersonIsEmployee, setQuickPersonIsEmployee] = useState(true);
  const [addMode, setAddMode] = useState<"direct" | "invite">("direct");
  const [targetEmail, setTargetEmail] = useState("");
  const [initialPassword, setInitialPassword] = useState(() => generateSecurePassword());
  const [selectedRoleKeyForAdd, setSelectedRoleKeyForAdd] = useState("member");
  const [selectedAccessScopeForAdd, setSelectedAccessScopeForAdd] =
    useState<AccessScope>("full");
  const [submittingMember, setSubmittingMember] = useState(false);

  // Edição de Papel e Redefinição de Senha
  const [editingMember, setEditingMember] = useState<MemberItem | null>(null);
  const [editingMemberRoleKey, setEditingMemberRoleKey] = useState("member");
  const [editingMemberAccessScope, setEditingMemberAccessScope] =
    useState<AccessScope>("full");
  const [resetPasswordMember, setResetPasswordMember] = useState<MemberItem | null>(null);
  const [newPasswordInput, setNewPasswordInput] = useState("");
  const [savingPasswordReset, setSavingPasswordReset] = useState(false);
  const [editingPersonId, setEditingPersonId] = useState<string | null>(null);

  // Filtros de Convites (/pes/usuarios/convites)
  const [inviteSearch, setInviteSearch] = useState("");
  const [showInviteForm, setShowInviteForm] = useState(false);
  const [acceptTokenInput, setAcceptTokenInput] = useState("");
  const [showAcceptTokenCard, setShowAcceptTokenCard] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  // Gestão de Papéis (/pes/usuarios/papeis)
  const [roleFilterTab, setRoleFilterTab] = useState<"all" | "system" | "custom">("all");
  const [roleSearch, setRoleSearch] = useState("");
  const [showRoleEditor, setShowRoleEditor] = useState(false);
  const [editingRoleKey, setEditingRoleKey] = useState<string | null>(null);
  const [roleNameInput, setRoleNameInput] = useState("");
  const [roleKeyInput, setRoleKeyInput] = useState("");
  const [roleDescInput, setRoleDescInput] = useState("");
  const [roleBaseInput, setRoleBaseInput] = useState<BaseRoleType>("member");
  const [savingRole, setSavingRole] = useState(false);

  // Matriz de Permissões (/pes/usuarios/permissoes)
  const [matrixRoleKey, setMatrixRoleKey] = useState<string>("admin");
  const [matrixAppFilter, setMatrixAppFilter] = useState<string>("all");
  const [matrixSearch, setMatrixSearch] = useState("");
  const [matrixDraft, setMatrixDraft] = useState<Record<string, SlicePermissionFlags>>({});
  const [savingMatrix, setSavingMatrix] = useState(false);

  const loadAllData = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const [membersRes, invitesRes, rolesRes, personsRes] = await Promise.all([
        AXIOS_INSTANCE.get<MemberItem[] | { items: MemberItem[] }>(
          `/api/v1/workspaces/${activeWorkspace.id}/members`
        ),
        AXIOS_INSTANCE.get<InviteItem[] | { items: InviteItem[] }>(
          `/api/v1/workspaces/${activeWorkspace.id}/invites`
        ).catch(() => ({ data: [] })),
        AXIOS_INSTANCE.get<RoleDefinitionItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/roles`
        ).catch(() => ({ data: [] })),
        AXIOS_INSTANCE.get<PersonDirectoryOption[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/pessoas/list`
        ).catch(() => ({ data: [] })),
      ]);

      const mList = Array.isArray(membersRes.data)
        ? membersRes.data
        : (membersRes.data as { items?: MemberItem[] })?.items || [];
      const iList = Array.isArray(invitesRes.data)
        ? invitesRes.data
        : (invitesRes.data as { items?: InviteItem[] })?.items || [];
      const rList = Array.isArray(rolesRes.data) ? rolesRes.data : [];
      const pList = Array.isArray(personsRes.data) ? personsRes.data : [];

      setMembers(mList);
      setInvites(iList);
      setRoles(rList);
      setPersonsList(pList);
    } catch (err) {
      console.error("Erro ao carregar dados de Usuários & RBAC:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    loadAllData();
  }, [loadAllData]);

  // Deep-link ?person=<slug> (e legado ?personId=<uuid>) vindo do diretório de Pessoas
  useEffect(() => {
    if (!search || personsList.length === 0) return;
    try {
      const params = new URLSearchParams(search);
      const qPerson = params.get("person")?.trim();
      const qPersonId = params.get("personId")?.trim();
      const rawLookup = qPerson || qPersonId;
      if (!rawLookup) return;
      const lowerLookup = rawLookup.toLowerCase();
      const targetPerson = personsList.find(
        (p) => p.id === rawLookup || Boolean(p.slug && p.slug.toLowerCase() === lowerLookup)
      );
      if (!targetPerson) return;

      const canonicalSlug = targetPerson.slug || targetPerson.id;
      if (qPersonId || (qPerson && canonicalSlug && qPerson !== canonicalSlug)) {
        const nextParams = new URLSearchParams(search);
        nextParams.delete("personId");
        nextParams.set("person", canonicalSlug);
        const nextQs = nextParams.toString();
        navigate(nextQs ? `${pathname}?${nextQs}` : pathname, { replace: true });
      }

      const existingMember = members.find((m) => m.person_id === targetPerson.id);
      if (existingMember) {
        setMemberSearch(existingMember.email);
      } else {
        setPersonSourceMode("existing");
        setSelectedPersonId(targetPerson.id);
        setTargetEmail(targetPerson.ct_main_email || "");
        setShowAddMemberCard(true);
      }
    } catch {
      // ignore invalid query params
    }
  }, [search, pathname, navigate, personsList, members]);

  useEffect(() => {
    const handler = () => {
      loadAllData();
    };
    window.addEventListener("softforge:slice-settings-updated", handler);
    return () => window.removeEventListener("softforge:slice-settings-updated", handler);
  }, [loadAllData]);

  useEffect(() => {
    const target = roles.find((r) => r.role_key === matrixRoleKey) || roles[0];
    if (target) {
      if (target.role_key !== matrixRoleKey) {
        setMatrixRoleKey(target.role_key);
      }
      setMatrixDraft(target.permissions || {});
    }
  }, [roles, matrixRoleKey]);

  const availablePersonOptions = useMemo<SearchableOption[]>(() => {
    const linkedPersonIds = new Set(
      members.map((m) => m.person_id).filter((id): id is string => Boolean(id))
    );
    return personsList
      .filter((p) => !linkedPersonIds.has(p.id) && !p.user_id)
      .map((p) => ({
        value: p.id,
        label: `#${p.code} — ${p.name}`,
        subtitle: [
          p.person_type,
          p.is_employee ? "Colaborador" : null,
          p.ct_main_email || "Sem e-mail cadastrado",
        ]
          .filter(Boolean)
          .join(" · "),
      }));
  }, [personsList, members]);

  const selectedPersonRecord = useMemo(
    () => personsList.find((p) => p.id === selectedPersonId) || null,
    [personsList, selectedPersonId]
  );

  const handleSelectExistingPerson = (personId: string) => {
    setSelectedPersonId(personId);
    const found = personsList.find((p) => p.id === personId);
    if (found && found.ct_main_email) {
      setTargetEmail(found.ct_main_email);
    }
  };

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

  const resetProvisionForm = () => {
    setSelectedPersonId("");
    setQuickPersonName("");
    setQuickPersonDoc("");
    setQuickPersonWhatsapp("");
    setQuickPersonIsEmployee(true);
    setTargetEmail("");
    setInitialPassword(generateSecurePassword());
    setSelectedAccessScopeForAdd("full");
  };

  const matchedRoleForAdd = roles.find((r) => r.role_key === selectedRoleKeyForAdd);
  const isAddRoleOwner =
    selectedRoleKeyForAdd === "owner" || matchedRoleForAdd?.base_role === "owner";

  const matchedRoleForEdit = roles.find((r) => r.role_key === editingMemberRoleKey);
  const isEditRoleOwner =
    editingMember?.role === "owner" ||
    editingMemberRoleKey === "owner" ||
    matchedRoleForEdit?.base_role === "owner";

  // No celular, o formulário abre acima da lista e ficaria fora da tela.
  useEffect(() => {
    if (isMobile && (editingMember || resetPasswordMember)) {
      memberFormRef.current?.scrollIntoView?.({ block: "start" });
    }
  }, [isMobile, editingMember, resetPasswordMember]);

  // --- Handlers de Usuários & Convites ---

  const handleAddOrInviteSubmit = async (
    e: React.FormEvent,
    forcedMode?: "direct" | "invite"
  ) => {
    e.preventDefault();
    const effectiveMode = forcedMode || addMode;
    if (!activeWorkspace || !targetEmail.trim()) return;

    if (
      activeSubPage === "membros" &&
      personSourceMode === "existing" &&
      availablePersonOptions.length > 0 &&
      !selectedPersonId
    ) {
      setFeedback({
        type: "error",
        text: "Selecione a Pessoa em Pessoas ou alterne para 'Cadastrar Nova Pessoa'.",
      });
      return;
    }

    if (personSourceMode === "quick" && !quickPersonName.trim()) {
      setFeedback({
        type: "error",
        text: "Informe o nome completo para o cadastro rápido da Pessoa.",
      });
      return;
    }

    setSubmittingMember(true);
    setFeedback(null);

    const matchedRole = roles.find((r) => r.role_key === selectedRoleKeyForAdd);
    const baseRole: BaseRoleType = matchedRole ? matchedRole.base_role : "member";
    const allowedModulesForAdd =
      baseRole === "owner" || selectedAccessScopeForAdd === "custom"
        ? null
        : getAccessScopeModules(selectedAccessScopeForAdd);

    const personPayload =
      personSourceMode === "existing" && selectedPersonId
        ? { person_id: selectedPersonId }
        : personSourceMode === "quick" && quickPersonName.trim()
          ? {
              person_name: quickPersonName.trim(),
              person_doc_num: quickPersonDoc.trim() || undefined,
              person_whatsapp_phone: quickPersonWhatsapp.trim() || undefined,
              person_is_employee: quickPersonIsEmployee,
            }
          : {};

    try {
      if (effectiveMode === "direct") {
        const res = await AXIOS_INSTANCE.post<MemberItem>(
          `/api/v1/workspaces/${activeWorkspace.id}/members`,
          {
            email: targetEmail.trim(),
            role: baseRole,
            custom_role_key: selectedRoleKeyForAdd,
            allowed_modules: allowedModulesForAdd,
            initial_password: initialPassword.trim() || undefined,
            ...personPayload,
          }
        );
        const createdInfo = res.data.user_created
          ? "Conta criada com a senha inicial definida"
          : "Conta existente vinculada";
        setFeedback({
          type: "success",
          text: `Usuário '${res.data.full_name || targetEmail.trim()}' habilitado com sucesso (${createdInfo})!`,
        });
      } else {
        await AXIOS_INSTANCE.post(`/api/v1/workspaces/${activeWorkspace.id}/invites`, {
          email: targetEmail.trim(),
          role: baseRole,
          custom_role_key: selectedRoleKeyForAdd,
          allowed_modules: allowedModulesForAdd,
          ...personPayload,
        });
        setFeedback({
          type: "success",
          text: `Convite enviado para '${targetEmail.trim()}' com validade de 7 dias!`,
        });
      }
      resetProvisionForm();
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
          "Não foi possível concluir o provisionamento do usuário.",
      });
    } finally {
      setSubmittingMember(false);
    }
  };

  const handleUpdateMemberRole = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !editingMember) return;
    setFeedback(null);

    const matchedRole = roles.find((r) => r.role_key === editingMemberRoleKey);
    const baseRole: BaseRoleType = matchedRole ? matchedRole.base_role : "member";
    const isOwnerMemberOrRole =
      editingMember.role === "owner" || baseRole === "owner" || editingMemberRoleKey === "owner";

    const patchPayload: {
      role: BaseRoleType;
      custom_role_key: string;
      allowed_modules?: string[] | null;
    } = {
      role: baseRole,
      custom_role_key: editingMemberRoleKey,
    };
    if (!isOwnerMemberOrRole && editingMemberAccessScope !== "custom") {
      patchPayload.allowed_modules = getAccessScopeModules(editingMemberAccessScope);
    }

    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/members/${editingMember.user_id}`,
        patchPayload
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
          "Erro ao atualizar papel do usuário.",
      });
    }
  };

  const handleResetMemberPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !resetPasswordMember || newPasswordInput.trim().length < 8) return;
    setSavingPasswordReset(true);
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/members/${resetPasswordMember.user_id}/reset-password`,
        {
          new_password: newPasswordInput.trim(),
        }
      );
      setFeedback({
        type: "success",
        text: `Senha de ${resetPasswordMember.full_name || resetPasswordMember.email} redefinida com sucesso!`,
      });
      setResetPasswordMember(null);
      setNewPasswordInput("");
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Não foi possível redefinir a senha deste usuário.",
      });
    } finally {
      setSavingPasswordReset(false);
    }
  };

  const handleReactivatePersonAccess = async (member: MemberItem) => {
    if (!activeWorkspace) return;
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/members/${member.user_id}`,
        {
          reactivate_person_access: true,
        }
      );
      setFeedback({
        type: "success",
        text: `Cadastro em Pessoas e acesso de ${member.full_name || member.email} reativados!`,
      });
      await loadAllData();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Não foi possível reativar o acesso da pessoa.",
      });
    }
  };

  const handleRemoveMember = async (member: MemberItem) => {
    if (!activeWorkspace) return;
    // No celular, um toque errado bastaria para tirar o acesso.
    if (
      isMobile &&
      !window.confirm(`Revogar o acesso de ${member.full_name || member.email}?`)
    ) {
      return;
    }
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/members/${member.user_id}`
      );
      setFeedback({
        type: "success",
        text: `Acesso de usuário de ${member.email} revogado. O cadastro da Pessoa em Pessoas foi preservado.`,
      });
      await loadAllData();
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Erro ao revogar acesso do usuário.",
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
        allowed_modules: invite.allowed_modules ?? null,
        person_id: invite.person_id || undefined,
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

  // --- Handlers de Papéis Customizados (/pes/usuarios/papeis) ---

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

  // --- Handlers da Matriz de Permissões (/pes/usuarios/permissoes) ---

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

  const suspendedCount = useMemo(
    () => members.filter((m) => Boolean(m.access_suspended)).length,
    [members]
  );

  const filteredMembers = useMemo(() => {
    const q = memberSearch.trim().toLowerCase();
    return members.filter((m) => {
      if (memberTab === "leadership" && m.role !== "owner" && m.role !== "admin") return false;
      if (memberTab === "operational" && m.role !== "member") return false;
      if (memberTab === "viewer" && m.role !== "viewer") return false;
      if (memberTab === "suspended" && !m.access_suspended) return false;
      if (!q) return true;
      const roleTitle = getRoleDisplayName(m.role, m.custom_role_key, m.role_label).toLowerCase();
      return (
        (m.full_name || "").toLowerCase().includes(q) ||
        (m.person_name || "").toLowerCase().includes(q) ||
        String(m.person_code || "").includes(q) ||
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
        (i.person_name || "").toLowerCase().includes(q) ||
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

  const isCurrentOperatorOwner = activeWorkspace?.role === "owner";
  // Mesma regra da API: gerir usuários, convites e papéis exige papel mínimo "admin".
  const canManageUsers = isCurrentOperatorOwner || activeWorkspace?.role === "admin";

  const renderMemberActions = (m: MemberItem) => {
    const isOwnerMember = m.role === "owner";
    const canResetThisPassword = !isOwnerMember || isCurrentOperatorOwner;
    return (
      <ActionMenu title={`Ações para ${m.full_name || m.email}`}>
        {canManageUsers && (
          <>
            <ActionMenuItem
              icon={<IconEdit size={14} />}
              label="Alterar Papel / Cargo"
              disabled={isOwnerMember}
              onClick={() => {
                setEditingMember(m);
                setEditingMemberRoleKey(m.custom_role_key || m.role);
                setEditingMemberAccessScope(getAccessScope(m));
              }}
            />
            <ActionMenuItem
              icon={<IconKey size={14} />}
              label="Redefinir Senha de Acesso"
              disabled={!canResetThisPassword}
              onClick={() => {
                setResetPasswordMember(m);
                setNewPasswordInput(generateSecurePassword());
              }}
            />
            {m.access_suspended && (
              <ActionMenuItem
                icon={<IconUserCheck size={14} />}
                label="Reativar Acesso da Pessoa"
                onClick={() => handleReactivatePersonAccess(m)}
              />
            )}
          </>
        )}
        <ActionMenuItem
          icon={m.person_id ? <IconExternalLink size={14} /> : <IconUsers size={14} />}
          label={m.person_id ? "Editar Pessoa" : "Ver Cadastro em Pessoas"}
          onClick={() => {
            if (m.person_id) {
              setEditingPersonId(m.person_id);
            } else {
              navigate("/pes/todas");
            }
          }}
        />
        <ActionMenuItem
          icon={<IconCopy size={14} />}
          label={
            copiedId === m.id ? "E-mail Copiado!" : "Copiar E-mail"
          }
          onClick={() => handleCopyText(m.email, m.id)}
        />
        {canManageUsers && (
          <>
            <ActionMenuSeparator />
            <ActionMenuItem
              icon={<IconTrash size={14} />}
              label="Revogar Acesso de Usuário"
              variant="danger"
              disabled={isOwnerMember}
              onClick={() => handleRemoveMember(m)}
            />
          </>
        )}
      </ActionMenu>
    );
  };

  const renderMemberStatus = (m: MemberItem) =>
    m.access_suspended ? (
      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-destructive">
        <span className="h-1.5 w-1.5 rounded-full bg-destructive" />
        Suspenso (
        {m.person_is_trashed
          ? "Na Lixeira"
          : m.person_status === "blocked"
            ? "Bloqueado"
            : "Inativo"}
        )
      </span>
    ) : (
      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-emerald-600 dark:text-emerald-400">
        <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
        Ativo
      </span>
    );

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
          SUB-PÁGINA 1: /pes/usuarios/membros (Usuários Ativos)
         ========================================================================== */}
      {activeSubPage === "membros" && (
        <>
          <ListingHeader
            title="Usuários do Sistema"
            subtitle="Provisione acessos por Pessoas, senhas e papéis RBAC."
            primaryActionLabel={canManageUsers ? "Novo Usuário" : undefined}
            primaryActionIcon={<IconUserPlus size={15} stroke={2} />}
            onPrimaryAction={() => {
              if (!showAddMemberCard && availablePersonOptions.length === 0) {
                setPersonSourceMode("quick");
              }
              setShowAddMemberCard((v) => !v);
            }}
          />

          {showAddMemberCard && (
            <Card className="border-primary/40 bg-card shadow-xs">
              <CardHeader className="pb-3">
                <CardTitle className="text-sm sm:text-base font-bold">
                  Criar Usuário a partir de Pessoas
                </CardTitle>
                <CardDescription className="text-xs">
                  Selecione uma pessoa cadastrada no App Pessoas (ou cadastre rapidamente) e escolha
                  entre liberar acesso imediato com senha inicial ou enviar convite de 7 dias.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form onSubmit={(e) => handleAddOrInviteSubmit(e)} className="space-y-4">
                  {/* Origem da Pessoa */}
                  <div className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-foreground">
                        1. Vínculo no Cadastro Único de Pessoas
                      </span>
                      <div className="flex items-center gap-1.5">
                        <Button
                          type="button"
                          size="sm"
                          variant={personSourceMode === "existing" ? "default" : "outline"}
                          onClick={() => setPersonSourceMode("existing")}
                          className="h-7 text-xs gap-1.5"
                        >
                          <IconUsers size={13} />
                          <span>Selecionar de Pessoas ({availablePersonOptions.length})</span>
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant={personSourceMode === "quick" ? "default" : "outline"}
                          onClick={() => setPersonSourceMode("quick")}
                          className="h-7 text-xs gap-1.5"
                        >
                          <IconPlus size={13} />
                          <span>Cadastrar Nova Pessoa</span>
                        </Button>
                      </div>
                    </div>

                    {personSourceMode === "existing" ? (
                      <div className="space-y-1.5">
                        <SearchableSelect
                          options={availablePersonOptions}
                          value={selectedPersonId}
                          onChange={handleSelectExistingPerson}
                          placeholder={
                            availablePersonOptions.length > 0
                              ? "Pesquisar pessoa por nome, #código ou e-mail..."
                              : "Todas as pessoas ativas já possuem usuário — clique em 'Cadastrar Nova Pessoa'"
                          }
                        />
                        {selectedPersonRecord && !selectedPersonRecord.ct_main_email && (
                          <p className="text-[11px] text-muted-foreground">
                            <strong>#{selectedPersonRecord.code} — {selectedPersonRecord.name}</strong>{" "}
                            ainda não possui e-mail salvo em Pessoas. O e-mail informado abaixo será
                            gravado automaticamente na ficha da pessoa.
                          </p>
                        )}
                      </div>
                    ) : (
                      <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                        <div className="md:col-span-5 space-y-1">
                          <label className="text-xs font-normal text-muted-foreground">
                            Nome Completo *
                          </label>
                          <ClearableInput
                            required
                            placeholder="Nome completo do colaborador ou usuário"
                            value={quickPersonName}
                            onChange={(e) => setQuickPersonName(e.target.value)}
                            onClear={() => setQuickPersonName("")}
                            className="h-8 text-xs"
                          />
                        </div>
                        <div className="md:col-span-3 space-y-1">
                          <label className="text-xs font-normal text-muted-foreground">
                            CPF / CNPJ (opcional)
                          </label>
                          <ClearableInput
                            placeholder="000.000.000-00"
                            value={quickPersonDoc}
                            onChange={(e) => setQuickPersonDoc(e.target.value)}
                            onClear={() => setQuickPersonDoc("")}
                            className="h-8 text-xs"
                          />
                        </div>
                        <div className="md:col-span-4 space-y-1">
                          <label className="text-xs font-normal text-muted-foreground">
                            WhatsApp / Celular (opcional)
                          </label>
                          <ClearableInput
                            placeholder="(11) 99999-9999"
                            value={quickPersonWhatsapp}
                            onChange={(e) => setQuickPersonWhatsapp(e.target.value)}
                            onClear={() => setQuickPersonWhatsapp("")}
                            className="h-8 text-xs"
                          />
                        </div>
                        <div className="md:col-span-12 flex items-center gap-2 pt-0.5">
                          <Switch
                            checked={quickPersonIsEmployee}
                            onCheckedChange={setQuickPersonIsEmployee}
                          />
                          <span className="text-xs text-muted-foreground">
                            Marcar também como <strong>Colaborador</strong> no App Pessoas
                          </span>
                        </div>
                      </div>
                    )}
                  </div>

                  {/* Credenciais e Papel RBAC */}
                  <div className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-foreground">
                        2. Credenciais de Acesso & Papel RBAC
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        <Button
                          type="button"
                          size="sm"
                          variant={addMode === "direct" ? "default" : "outline"}
                          onClick={() => setAddMode("direct")}
                          className="h-7 text-xs gap-1.5"
                        >
                          <IconUserCheck size={13} />
                          <span>Criar Acesso Imediato (Senha Inicial)</span>
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant={addMode === "invite" ? "default" : "outline"}
                          onClick={() => setAddMode("invite")}
                          className="h-7 text-xs gap-1.5"
                        >
                          <IconMail size={13} />
                          <span>Enviar Convite por E-mail / Link (7 dias)</span>
                        </Button>
                      </div>
                    </div>

                    <div
                      className={`grid grid-cols-1 gap-4 ${
                        addMode === "direct" ? "md:grid-cols-2 lg:grid-cols-4" : "md:grid-cols-3"
                      }`}
                    >
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          E-mail de Login *
                        </label>
                        <ClearableInput
                          type="email"
                          required
                          placeholder="usuario@empresa.com"
                          value={targetEmail}
                          onChange={(e) => setTargetEmail(e.target.value)}
                          onClear={() => setTargetEmail("")}
                          className="h-8 text-xs"
                        />
                      </div>

                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Papel / Cargo RBAC
                        </label>
                        <SearchableSelect
                          options={roleOptionsForSelect}
                          value={selectedRoleKeyForAdd}
                          onChange={(val: string) => setSelectedRoleKeyForAdd(val || "member")}
                          placeholder="Selecionar papel..."
                        />
                      </div>

                      <div className="space-y-1">
                        <label
                          htmlFor="add-member-access-scope"
                          className="text-xs font-normal text-muted-foreground"
                        >
                          Escopo de Acesso
                        </label>
                        <AccessScopeSelect
                          id="add-member-access-scope"
                          value={selectedAccessScopeForAdd}
                          ownerOnly={isAddRoleOwner}
                          onChange={setSelectedAccessScopeForAdd}
                        />
                      </div>

                      {addMode === "direct" && (
                        <div className="space-y-1">
                          <label className="text-xs font-normal text-muted-foreground">
                            Senha Inicial (mín. 8 caracteres)
                          </label>
                          <div className="flex items-center gap-1.5">
                            <ClearableInput
                              type="text"
                              minLength={8}
                              placeholder="Senha inicial de acesso"
                              value={initialPassword}
                              onChange={(e) => setInitialPassword(e.target.value)}
                              onClear={() => setInitialPassword("")}
                              containerClassName="flex-1"
                              className="h-8 text-xs font-mono"
                            />
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => setInitialPassword(generateSecurePassword())}
                              title="Gerar nova senha segura"
                              className="h-8 px-2"
                            >
                              <IconSparkles size={14} />
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => handleCopyText(initialPassword, "init-pwd")}
                              disabled={!initialPassword}
                              title="Copiar senha inicial"
                              className="h-8 px-2"
                            >
                              {copiedId === "init-pwd" ? (
                                <IconCheck size={14} className="text-emerald-600" />
                              ) : (
                                <IconCopy size={14} />
                              )}
                            </Button>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center gap-2 pt-1">
                    <Button
                      type="submit"
                      size="sm"
                      disabled={submittingMember}
                      className="h-8 text-xs gap-1.5"
                    >
                      <IconCheck size={14} />
                      <span>
                        {submittingMember
                          ? "Processando..."
                          : addMode === "direct"
                            ? "Criar Usuário Agora"
                            : "Despachar Convite"}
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

          <div ref={memberFormRef} className="empty:hidden space-y-4">
            {editingMember && (
              <Card className="border-primary/40 bg-card shadow-xs">
                <CardHeader className="pb-3">
                  <CardTitle className="text-sm sm:text-base font-bold">
                    Alterar Papel RBAC de {editingMember.full_name || editingMember.email}
                  </CardTitle>
                  <CardDescription className="text-xs">
                    Selecione um papel nativo ou customizado para atualizar as permissões deste usuário.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form onSubmit={handleUpdateMemberRole} className="space-y-4 max-w-xl">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      <div className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground">
                          Papel / Cargo RBAC
                        </label>
                        <SearchableSelect
                          options={roleOptionsForSelect}
                          value={editingMemberRoleKey}
                          onChange={(val: string) => setEditingMemberRoleKey(val || "member")}
                          placeholder="Selecionar novo papel..."
                        />
                      </div>
                      <div className="space-y-1">
                        <label
                          htmlFor="edit-member-access-scope"
                          className="text-xs font-normal text-muted-foreground"
                        >
                          Escopo de Acesso
                        </label>
                        <AccessScopeSelect
                          id="edit-member-access-scope"
                          value={editingMemberAccessScope}
                          ownerOnly={isEditRoleOwner}
                          customLabel={
                            getAccessScope(editingMember) === "custom"
                              ? `Manter: ${formatMemberAccessScope(editingMember)}`
                              : undefined
                          }
                          onChange={setEditingMemberAccessScope}
                        />
                      </div>
                    </div>
                    <div className="flex items-center gap-2">
                      <Button type="submit" size="sm" className="h-8 text-xs gap-1.5">
                        <IconCheck size={14} />
                        <span>Salvar</span>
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

            {resetPasswordMember && (
              <Card className="border-primary/40 bg-card shadow-xs">
                <CardHeader className="pb-3">
                  <CardTitle className="text-sm sm:text-base font-bold">
                    Redefinir Senha de {resetPasswordMember.full_name || resetPasswordMember.email}
                  </CardTitle>
                  <CardDescription className="text-xs">
                    A nova senha entrará em vigor imediatamente e todas as sessões anteriores deste
                    usuário serão revogadas por segurança.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  <form onSubmit={handleResetMemberPassword} className="space-y-4 max-w-xl">
                    <div className="flex items-center gap-2">
                      <ClearableInput
                        type="text"
                        required
                        minLength={8}
                        placeholder="Nova senha (mínimo 8 caracteres)"
                        value={newPasswordInput}
                        onChange={(e) => setNewPasswordInput(e.target.value)}
                        onClear={() => setNewPasswordInput("")}
                        containerClassName="flex-1"
                        className="h-8 text-xs font-mono"
                      />
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        onClick={() => setNewPasswordInput(generateSecurePassword())}
                        className="h-8 text-xs gap-1"
                      >
                        <IconSparkles size={14} />
                        <span>Gerar</span>
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={!newPasswordInput}
                        onClick={() => handleCopyText(newPasswordInput, "reset-pwd")}
                        className="h-8 text-xs gap-1"
                      >
                        <IconCopy size={14} />
                        <span>{copiedId === "reset-pwd" ? "Copiada!" : "Copiar"}</span>
                      </Button>
                    </div>
                    <div className="flex items-center gap-2">
                      <Button
                        type="submit"
                        size="sm"
                        disabled={savingPasswordReset || newPasswordInput.trim().length < 8}
                        className="h-8 text-xs gap-1.5"
                      >
                        <IconCheck size={14} />
                        <span>{savingPasswordReset ? "Salvando..." : "Salvar"}</span>
                      </Button>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => {
                          setResetPasswordMember(null);
                          setNewPasswordInput("");
                        }}
                        className="h-8 text-xs"
                      >
                        Cancelar
                      </Button>
                    </div>
                  </form>
                </CardContent>
              </Card>
            )}
          </div>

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
              ...(suspendedCount > 0
                ? [{ id: "suspended", label: "Suspensos", count: suspendedCount }]
                : []),
            ]}
            activeTab={memberTab}
            onTabChange={(id) =>
              setMemberTab(
                id as "all" | "leadership" | "operational" | "viewer" | "suspended"
              )
            }
            searchValue={memberSearch}
            onSearchChange={setMemberSearch}
            searchPlaceholder="Buscar por pessoa, #código, e-mail ou papel..."
            kebabMenu={
              <ActionMenu title="Ações globais de usuários">
                <ActionMenuItem
                  icon={<IconRefresh size={14} />}
                  label="Atualizar Lista de Usuários"
                  onClick={loadAllData}
                />
                <ActionMenuItem
                  icon={<IconUsers size={14} />}
                  label="Abrir Diretório Todas as Pessoas"
                  onClick={() => navigate("/pes/todas")}
                />
                <ActionMenuItem
                  icon={<IconShieldLock size={14} />}
                  label="Gerenciar Papéis & Cargos"
                  onClick={() => navigate("/pes/usuarios/papeis")}
                />
                <ActionMenuItem
                  icon={<IconKey size={14} />}
                  label="Abrir Matriz de Permissões"
                  onClick={() => navigate("/pes/usuarios/permissoes")}
                />
              </ActionMenu>
            }
          />

          {isMobile && filteredMembers.length > 0 ? (
            <MembersMobileList
              key={`${memberTab}:${memberSearch}`}
              items={filteredMembers.map((m) => ({
                id: m.id,
                name: m.person_name || m.full_name || "Usuário",
                email: m.email,
                role: getRoleDisplayName(m.role, m.custom_role_key, m.role_label),
                scope: formatMemberAccessScope(m),
                status: renderMemberStatus(m),
                actions: renderMemberActions(m),
              }))}
            />
          ) : (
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
                    <th className="py-2.5 px-4">Usuário & Vínculo em Pessoas</th>
                    <th className="py-2.5 px-4">E-mail de Login</th>
                    <th className="py-2.5 px-4">Papel / Cargo Atribuído</th>
                    <th className="py-2.5 px-4">Escopo de Acesso</th>
                    <th className="py-2.5 px-4">Status de Acesso</th>
                    <th className="py-2.5 px-4">Ingresso</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border text-xs">
                  {filteredMembers.map((m, idx) => {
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
                          {renderMemberActions(m)}
                        </td>
                        <td className="py-2.5 px-4">
                          <div className="font-semibold text-foreground">
                            {m.person_name || m.full_name || "Usuário"}
                          </div>
                          {m.person_code ? (
                            <button
                              type="button"
                              onClick={() => {
                                if (m.person_id) {
                                  setEditingPersonId(m.person_id);
                                } else {
                                  navigate("/pes/todas");
                                }
                              }}
                              title={m.person_id ? "Editar Pessoa vinculada" : "Ver em Pessoas"}
                              className="inline-flex items-center gap-1 text-[11px] font-mono text-primary hover:underline"
                            >
                              <span>
                                Pessoa #{m.person_code} · {m.person_name || m.full_name}
                              </span>
                              {m.person_id ? (
                                <IconExternalLink size={11} className="shrink-0" />
                              ) : null}
                            </button>
                          ) : (
                            <span className="text-[11px] text-muted-foreground">
                              Conta vinculada
                            </span>
                          )}
                        </td>
                        <td className="py-2.5 px-4 font-mono text-muted-foreground">
                          {m.email}
                        </td>
                        <td className="py-2.5 px-4">
                          <span className="font-semibold text-foreground">{roleTitle}</span>
                          <span className="ml-1.5 font-mono text-[10px] uppercase text-muted-foreground">
                            [{m.role}]
                          </span>
                        </td>
                        <td className="py-2.5 px-4 text-xs text-muted-foreground">
                          {formatMemberAccessScope(m)}
                        </td>
                        <td className="py-2.5 px-4">
                          {renderMemberStatus(m)}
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
                  title="Nenhum usuário encontrado para este filtro"
                  description="Limpe a busca ou crie um novo usuário a partir do cadastro de Pessoas."
                  actionLabel={canManageUsers ? "Novo Usuário" : undefined}
                  onAction={() => setShowAddMemberCard(true)}
                />
              )}
            </DataTableCard>
          )}
        </>
      )}

      {/* ==========================================================================
          SUB-PÁGINA 2: /pes/usuarios/convites (Convites Pendentes)
         ========================================================================== */}
      {activeSubPage === "convites" && (
        <>
          <ListingHeader
            title="Convites Pendentes"
            subtitle="Tokens de adesão de 7 dias vinculados a Pessoas."
            primaryActionLabel={canManageUsers ? "Novo Convite" : undefined}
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
                  Emitir Novo Convite de Usuário
                </CardTitle>
                <CardDescription className="text-xs">
                  Selecione opcionalmente uma Pessoa em Pessoas, gere um token criptográfico de 7
                  dias e despache e-mail automático.
                </CardDescription>
              </CardHeader>
              <CardContent>
                <form
                  onSubmit={(e) => handleAddOrInviteSubmit(e, "invite")}
                  className="space-y-4"
                >
                  <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        Pessoa em Pessoas (opcional)
                      </label>
                      <SearchableSelect
                        options={availablePersonOptions}
                        value={selectedPersonId}
                        onChange={handleSelectExistingPerson}
                        placeholder="Vincular pessoa existente..."
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-xs font-normal text-muted-foreground">
                        E-mail do Convidado *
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

                    <div className="space-y-1">
                      <label
                        htmlFor="invite-member-access-scope"
                        className="text-xs font-normal text-muted-foreground"
                      >
                        Escopo de Acesso
                      </label>
                      <AccessScopeSelect
                          id="invite-member-access-scope"
                          value={selectedAccessScopeForAdd}
                          ownerOnly={isAddRoleOwner}
                          onChange={setSelectedAccessScopeForAdd}
                        />
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <Button
                      type="submit"
                      size="sm"
                      disabled={submittingMember}
                      className="h-8 text-xs gap-1.5"
                    >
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
            searchPlaceholder="Filtrar por pessoa, e-mail ou papel..."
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
                  <th className="py-2.5 px-4">E-mail & Pessoa</th>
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
                    <td className="py-2.5 px-4">
                      <div className="font-semibold text-foreground">{inv.email}</div>
                      {inv.person_name && (
                        <div className="text-[11px] text-muted-foreground">
                          Pessoa #{inv.person_code} · {inv.person_name}
                        </div>
                      )}
                    </td>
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
                description="Envie um novo convite por e-mail ou crie acesso imediato na aba Usuários Ativos."
                actionLabel={canManageUsers ? "Emitir Novo Convite" : undefined}
                onAction={() => setShowInviteForm(true)}
              />
            )}
          </DataTableCard>
        </>
      )}

      {/* ==========================================================================
          SUB-PÁGINA 3: /pes/usuarios/papeis (Papéis & Cargos)
         ========================================================================== */}
      {activeSubPage === "papeis" && (
        <>
          <ListingHeader
            title="Papéis & Cargos (RBAC)"
            subtitle="Papéis nativos e criação de cargos customizados por Workspace."
            primaryActionLabel={canManageUsers ? "Novo Papel Customizado" : undefined}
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
                      <span>{savingRole ? "Salvando..." : "Salvar"}</span>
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
                  onClick={() => navigate("/pes/usuarios/permissoes")}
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
                  <th className="py-2.5 px-4 text-center">Usuários</th>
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
                              navigate("/pes/usuarios/permissoes");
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
                actionLabel={canManageUsers ? "Novo Papel Customizado" : undefined}
                onAction={openCreateRoleForm}
              />
            )}
          </DataTableCard>
        </>
      )}

      {/* ==========================================================================
          SUB-PÁGINA 4: /pes/usuarios/permissoes (Matriz de Permissões por Slice)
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
                <span>{savingMatrix ? "Salvando..." : "Salvar"}</span>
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
              <div className="w-48">
                <SearchableSelect
                  options={appFilterOptions}
                  value={matrixAppFilter}
                  onChange={(val) => setMatrixAppFilter(val || "all")}
                  placeholder="Filtrar por App..."
                />
              </div>
            }
            kebabMenu={
              <ActionMenu title="Ações da matriz de permissões">
                <ActionMenuItem
                  icon={<IconPlus size={14} />}
                  label="Criar Novo Papel Customizado"
                  onClick={() => {
                    navigate("/pes/usuarios/papeis");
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

      <PersonFormModal
        open={Boolean(editingPersonId)}
        workspaceId={activeWorkspace?.id}
        currentUserRole={activeWorkspace?.role}
        personId={editingPersonId}
        onClose={() => setEditingPersonId(null)}
        onSaved={async () => {
          setEditingPersonId(null);
          await loadAllData();
        }}
        onFeedback={(fb) => setFeedback(fb)}
      />
    </div>
  );
};

export default MembersView;
