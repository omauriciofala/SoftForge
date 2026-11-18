import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconArrowsExchange,
  IconBrandWhatsapp,
  IconBuilding,
  IconCheck,
  IconCopy,
  IconDownload,
  IconEdit,
  IconEye,
  IconFileText,
  IconIdBadge2,
  IconKey,
  IconLink,
  IconMail,
  IconMapPin,
  IconPaperclip,
  IconPhone,
  IconRefresh,
  IconRotateClockwise,
  IconSearch,
  IconShieldCheck,
  IconSparkles,
  IconTrash,
  IconUpload,
  IconUser,
  IconUserPlus,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { MaskedInput } from "@/components/ui/masked-input";
import { ListingFilters } from "@/components/ui/page-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";
import { AttachmentModal } from "@/features/storage/AttachmentModal";
import {
  formatFileSize,
  getFileCode,
  PERSON_DOCUMENT_ROLE_OPTIONS,
  type StoredFileItem,
  withAuthMediaUrl,
} from "@/features/storage/types";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  PERSON_ROLE_DEFINITIONS,
  PessoasBootstrapResponse,
  PessoasDependenciesResponse,
  PessoasGroup,
  PessoasInviteRead,
  PessoasOverviewKPIs,
  PessoasPerson,
  brToIsoDate,
  buildWhatsAppUrl,
  formatCpfCnpj,
  formatPhoneBr,
  isoToBrDate,
  onlyDigits,
} from "./pessoasApi";

export interface PessoasDirectoryEngineProps {
  presetRole?: "customer" | "supplier" | "employee" | "contact";
  createTriggerCounter?: number;
  inviteTriggerCounter?: number;
}

type ModalTab = "main" | "documents" | "contact" | "address";

interface PersonFormState {
  id: string | null;
  name: string;
  profile_name: string;
  doc_num: string;
  person_type: "PF" | "PJ" | "ND";
  status: "active" | "inactive" | "blocked";
  register_date_br: string;

  // PF
  pf_rg: string;
  pf_birth_date_br: string;
  pf_gender: string;
  mother_name: string;
  father_name: string;
  place_of_birth: string;
  education_level: string;
  marital_status: string;

  // PJ
  pj_state_number: string;
  pj_city_number: string;
  pj_foundation_date_br: string;
  pj_cnae: string;

  // Contatos
  ct_main_email: string;
  ct_website_url: string;
  ct_mobile_phone: string;
  ct_whatsapp_phone: string;
  ct_landline_phone: string;

  // Endereço
  addr_postcode: string;
  addr_street: string;
  addr_number: string;
  addr_complement: string;
  addr_neighborhood: string;
  addr_city: string;
  addr_state: string;
  addr_ibge_code: string;

  // 10 Papéis
  is_customer: boolean;
  is_supplier: boolean;
  is_employee: boolean;
  is_outsourced: boolean;
  is_seller: boolean;
  is_driver: boolean;
  is_carrier: boolean;
  is_requester: boolean;
  is_user: boolean;
  is_contact: boolean;

  notes: string;
  group_ids: string[];
  whatsapp_contact_name: string | null;
}

function todayBr(): string {
  const now = new Date();
  const dd = String(now.getDate()).padStart(2, "0");
  const mm = String(now.getMonth() + 1).padStart(2, "0");
  const yyyy = now.getFullYear();
  return `${dd}/${mm}/${yyyy}`;
}

function makeEmptyForm(
  presetRole?: "customer" | "supplier" | "employee" | "contact"
): PersonFormState {
  return {
    id: null,
    name: "",
    profile_name: "",
    doc_num: "",
    person_type: "PF",
    status: "active",
    register_date_br: todayBr(),
    pf_rg: "",
    pf_birth_date_br: "",
    pf_gender: "",
    mother_name: "",
    father_name: "",
    place_of_birth: "",
    education_level: "",
    marital_status: "",
    pj_state_number: "",
    pj_city_number: "",
    pj_foundation_date_br: "",
    pj_cnae: "",
    ct_main_email: "",
    ct_website_url: "",
    ct_mobile_phone: "",
    ct_whatsapp_phone: "",
    ct_landline_phone: "",
    addr_postcode: "",
    addr_street: "",
    addr_number: "",
    addr_complement: "",
    addr_neighborhood: "",
    addr_city: "",
    addr_state: "",
    addr_ibge_code: "",
    is_customer: presetRole === "customer",
    is_supplier: presetRole === "supplier",
    is_employee: presetRole === "employee",
    is_outsourced: false,
    is_seller: false,
    is_driver: false,
    is_carrier: false,
    is_requester: false,
    is_user: false,
    is_contact: presetRole === "contact",
    notes: "",
    group_ids: [],
    whatsapp_contact_name: null,
  };
}

function personToForm(p: PessoasPerson): PersonFormState {
  return {
    id: p.id,
    name: p.name || "",
    profile_name: p.profile_name || "",
    doc_num: formatCpfCnpj(p.doc_num) === "—" ? "" : formatCpfCnpj(p.doc_num),
    person_type: p.person_type || "PF",
    status: p.status || "active",
    register_date_br: isoToBrDate(p.register_date) || todayBr(),
    pf_rg: p.pf_rg || "",
    pf_birth_date_br: isoToBrDate(p.pf_birth_date),
    pf_gender: p.pf_gender || "",
    mother_name: p.mother_name || "",
    father_name: p.father_name || "",
    place_of_birth: p.place_of_birth || "",
    education_level: p.education_level || "",
    marital_status: p.marital_status || "",
    pj_state_number: p.pj_state_number || "",
    pj_city_number: p.pj_city_number || "",
    pj_foundation_date_br: isoToBrDate(p.pj_foundation_date),
    pj_cnae: p.pj_cnae || "",
    ct_main_email: p.ct_main_email || "",
    ct_website_url: p.ct_website_url || "",
    ct_mobile_phone: formatPhoneBr(p.ct_mobile_phone),
    ct_whatsapp_phone: formatPhoneBr(p.ct_whatsapp_phone),
    ct_landline_phone: formatPhoneBr(p.ct_landline_phone),
    addr_postcode: p.addr_postcode || "",
    addr_street: p.addr_street || "",
    addr_number: p.addr_number || "",
    addr_complement: p.addr_complement || "",
    addr_neighborhood: p.addr_neighborhood || "",
    addr_city: p.addr_city || "",
    addr_state: p.addr_state || "",
    addr_ibge_code: p.addr_ibge_code || "",
    is_customer: Boolean(p.is_customer),
    is_supplier: Boolean(p.is_supplier),
    is_employee: Boolean(p.is_employee),
    is_outsourced: Boolean(p.is_outsourced),
    is_seller: Boolean(p.is_seller),
    is_driver: Boolean(p.is_driver),
    is_carrier: Boolean(p.is_carrier),
    is_requester: Boolean(p.is_requester),
    is_user: Boolean(p.is_user),
    is_contact: Boolean(p.is_contact),
    notes: p.notes || "",
    group_ids: p.group_ids || [],
    whatsapp_contact_name: p.whatsapp_contact_name,
  };
}

export const PessoasDirectoryEngine: React.FC<PessoasDirectoryEngineProps> = ({
  presetRole,
  createTriggerCounter = 0,
  inviteTriggerCounter = 0,
}) => {
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();
  const [loading, setLoading] = useState(true);
  const [persons, setPersons] = useState<PessoasPerson[]>([]);
  const [groups, setGroups] = useState<PessoasGroup[]>([]);
  const [educationLevels, setEducationLevels] = useState<string[]>([]);
  const [maritalStatuses, setMaritalStatuses] = useState<string[]>([]);
  const [kpis, setKpis] = useState<PessoasOverviewKPIs>({
    total_active: 0,
    total_trashed: 0,
    pf_count: 0,
    pj_count: 0,
    nd_count: 0,
    customers_count: 0,
    suppliers_count: 0,
    employees_count: 0,
    contacts_count: 0,
    users_count: 0,
    groups_count: 0,
    whatsapp_linked_count: 0,
    financas_linked_count: 0,
  });

  // Filters
  const [search, setSearch] = useState("");
  const [filterType, setFilterType] = useState<string>("all");
  const [filterRole, setFilterRole] = useState<string>(presetRole || "all");
  const [filterGroup, setFilterGroup] = useState<string>("all");
  const [filterStatus, setFilterStatus] = useState<string>("all");
  const [showTrashed, setShowTrashed] = useState(false);

  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  // Person Modal State (4 Tabs)
  const [modalOpen, setModalOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<ModalTab>("main");
  const [form, setForm] = useState<PersonFormState>(() => makeEmptyForm(presetRole));
  const [saving, setSaving] = useState(false);
  const [enrichingCnpj, setEnrichingCnpj] = useState(false);
  const [enrichingCep, setEnrichingCep] = useState(false);

  // Move / Unify Resources Modal State
  const [moveModalPerson, setMoveModalPerson] = useState<PessoasPerson | null>(null);
  const [moveDeps, setMoveDeps] = useState<PessoasDependenciesResponse | null>(null);
  const [moveTargetId, setMoveTargetId] = useState<string>("");
  const [moveSelectedKeys, setMoveSelectedKeys] = useState<string[]>([
    "financas_entries",
    "whatsapp_contact",
    "groups",
    "roles",
  ]);
  const [moveTrashSource, setMoveTrashSource] = useState(true);
  const [movingSubmitting, setMovingSubmitting] = useState(false);

  // External Self-Registration Link Modal
  const [inviteModalOpen, setInviteModalOpen] = useState(false);
  const [inviteResult, setInviteResult] = useState<PessoasInviteRead | null>(null);
  const [inviteCopied, setInviteCopied] = useState(false);

  // Documentos e Arquivos Digitais Vinculados à Pessoa (N:N Storage)
  const [personFiles, setPersonFiles] = useState<StoredFileItem[]>([]);
  const [loadingPersonFiles, setLoadingPersonFiles] = useState(false);
  const [linkExistingOpen, setLinkExistingOpen] = useState(false);
  const [availableStorageFiles, setAvailableStorageFiles] = useState<StoredFileItem[]>([]);
  const [selectedExistingFileId, setSelectedExistingFileId] = useState("");
  const [existingFileRole, setExistingFileRole] = useState("Titular");
  const [existingFileExpiresBr, setExistingFileExpiresBr] = useState("");
  const [linkingExistingFile, setLinkingExistingFile] = useState(false);
  const [uploadDocScope, setUploadDocScope] = useState<"personal" | "shared">("personal");
  const [personAttachmentModalOpen, setPersonAttachmentModalOpen] = useState(false);
  const [activePersonDocFile, setActivePersonDocFile] = useState<StoredFileItem | null>(null);
  const [copiedDocCodeId, setCopiedDocCodeId] = useState<string | null>(null);

  const fetchPersonLinkedFiles = useCallback(
    async (personId: string) => {
      if (!activeWorkspace || !personId) return;
      setLoadingPersonFiles(true);
      try {
        const res = await AXIOS_INSTANCE.get<StoredFileItem[]>(
          `/api/v1/workspaces/${activeWorkspace.id}/storage/persons/${personId}/files`
        );
        setPersonFiles(Array.isArray(res.data) ? res.data : []);
      } catch {
        setPersonFiles([]);
      } finally {
        setLoadingPersonFiles(false);
      }
    },
    [activeWorkspace]
  );

  const fetchAvailableStorageFiles = useCallback(async () => {
    if (!activeWorkspace) return;
    try {
      const res = await AXIOS_INSTANCE.get<{ items?: StoredFileItem[] }>(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/files?limit=200`
      );
      setAvailableStorageFiles(Array.isArray(res.data?.items) ? res.data.items : []);
    } catch {
      setAvailableStorageFiles([]);
    }
  }, [activeWorkspace]);

  useEffect(() => {
    if (modalOpen && form.id) {
      void fetchPersonLinkedFiles(form.id);
    } else {
      setPersonFiles([]);
      setLinkExistingOpen(false);
    }
  }, [modalOpen, form.id, fetchPersonLinkedFiles]);

  const handleLinkExistingFileToPerson = async () => {
    if (!activeWorkspace || !form.id || !selectedExistingFileId) return;
    setLinkingExistingFile(true);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/files/${selectedExistingFileId}/persons`,
        {
          person_id: form.id,
          role_label: existingFileRole || "Titular",
          expires_at: brToIsoDate(existingFileExpiresBr),
        }
      );
      setSelectedExistingFileId("");
      setExistingFileExpiresBr("");
      setLinkExistingOpen(false);
      await fetchPersonLinkedFiles(form.id);
      await fetchBootstrap();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Não foi possível vincular o arquivo selecionado.",
      });
    } finally {
      setLinkingExistingFile(false);
    }
  };

  const handleUnlinkFileFromPerson = async (fileId: string) => {
    if (!activeWorkspace || !form.id) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/storage/files/${fileId}/persons/${form.id}`
      );
      await fetchPersonLinkedFiles(form.id);
      await fetchBootstrap();
    } catch {
      setFeedback({ type: "error", text: "Erro ao desvincular documento da pessoa." });
    }
  };

  const fetchBootstrap = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const res = await AXIOS_INSTANCE.get<PessoasBootstrapResponse>(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/bootstrap?trashed=${showTrashed}`
      );
      setKpis(res.data.kpis);
      setPersons(res.data.persons);
      setGroups(res.data.groups);
      setEducationLevels(res.data.education_levels || []);
      setMaritalStatuses(res.data.marital_statuses || []);
    } catch {
      setFeedback({ type: "error", text: "Não foi possível carregar o cadastro de pessoas." });
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, showTrashed]);

  useEffect(() => {
    fetchBootstrap();
  }, [fetchBootstrap]);

  // Provisionamento & Gestão de Usuário de Acesso a partir de Pessoas
  const [userAccessPerson, setUserAccessPerson] = useState<PessoasPerson | null>(null);
  const [wsRolesList, setWsRolesList] = useState<
    Array<{ role_key: string; name: string; base_role: "owner" | "admin" | "member" | "viewer"; is_system: boolean }>
  >([]);
  const [userAccessMode, setUserAccessMode] = useState<"direct" | "invite">("direct");
  const [userAccessEmail, setUserAccessEmail] = useState("");
  const [userAccessRoleKey, setUserAccessRoleKey] = useState("member");
  const [userAccessPassword, setUserAccessPassword] = useState("");
  const [userAccessNewResetPwd, setUserAccessNewResetPwd] = useState("");
  const [userAccessSaving, setUserAccessSaving] = useState(false);
  const [userAccessCopied, setUserAccessCopied] = useState<string | null>(null);

  const generateSuggestedPassword = useCallback(() => {
    const upper = "ABCDEFGHJKLMNPQRSTUVWXYZ";
    const lower = "abcdefghijkmnopqrstuvwxyz";
    const digits = "23456789";
    const symbols = "@#$!";
    const all = upper + lower + digits + symbols;
    const pick = (chars: string) => chars[Math.floor(Math.random() * chars.length)];
    const parts = [pick(upper), pick(lower), pick(digits), pick(symbols)];
    for (let i = 0; i < 8; i += 1) parts.push(pick(all));
    return parts.join("");
  }, []);

  const handleOpenUserAccessModal = useCallback(
    async (person: PessoasPerson) => {
      if (!activeWorkspace) return;
      setUserAccessPerson(person);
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
      try {
        const res = await AXIOS_INSTANCE.get<
          Array<{ role_key: string; name: string; base_role: "owner" | "admin" | "member" | "viewer"; is_system: boolean }>
        >(`/api/v1/workspaces/${activeWorkspace.id}/roles`);
        if (Array.isArray(res.data)) {
          setWsRolesList(res.data);
        }
      } catch {
        // Fallback para papéis nativos
      }
    },
    [activeWorkspace, generateSuggestedPassword]
  );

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
    if (!activeWorkspace || !userAccessPerson || !userAccessEmail.trim()) return;
    setUserAccessSaving(true);
    setFeedback(null);

    const matchedRole = wsRolesList.find((r) => r.role_key === userAccessRoleKey);
    const baseRole = matchedRole ? matchedRole.base_role : "member";

    try {
      if (userAccessMode === "direct") {
        const res = await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/members`,
          {
            email: userAccessEmail.trim(),
            role: baseRole,
            custom_role_key: userAccessRoleKey,
            person_id: userAccessPerson.id,
            initial_password: userAccessPassword.trim() || undefined,
          }
        );
        setFeedback({
          type: "success",
          text: res.data?.user_created
            ? `Usuário criado com senha inicial e vinculado a #${userAccessPerson.code} — ${userAccessPerson.name}!`
            : `Conta existente vinculada com sucesso a #${userAccessPerson.code} — ${userAccessPerson.name}!`,
        });
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/invites`,
          {
            email: userAccessEmail.trim(),
            role: baseRole,
            custom_role_key: userAccessRoleKey,
            person_id: userAccessPerson.id,
          }
        );
        setFeedback({
          type: "success",
          text: `Convite de 7 dias enviado para '${userAccessEmail.trim()}' vinculado a #${userAccessPerson.code} — ${userAccessPerson.name}!`,
        });
      }
      setUserAccessPerson(null);
      await fetchBootstrap();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text:
          err?.response?.data?.message ||
          err?.response?.data?.detail ||
          "Não foi possível criar/convidar o usuário para esta pessoa.",
      });
    } finally {
      setUserAccessSaving(false);
    }
  };

  const handleUpdatePersonWorkspaceRole = async () => {
    if (!activeWorkspace || !userAccessPerson?.user_id) return;
    setUserAccessSaving(true);
    setFeedback(null);
    const matchedRole = wsRolesList.find((r) => r.role_key === userAccessRoleKey);
    const baseRole = matchedRole ? matchedRole.base_role : "member";
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/members/${userAccessPerson.user_id}`,
        {
          role: baseRole,
          custom_role_key: userAccessRoleKey,
          reactivate_person_access: Boolean(userAccessPerson.access_suspended),
        }
      );
      setFeedback({
        type: "success",
        text: `Papel RBAC de ${userAccessPerson.name} atualizado com sucesso!`,
      });
      setUserAccessPerson(null);
      await fetchBootstrap();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text:
          err?.response?.data?.message ||
          err?.response?.data?.detail ||
          "Não foi possível atualizar o papel do usuário.",
      });
    } finally {
      setUserAccessSaving(false);
    }
  };

  const handleResetPersonUserPassword = async () => {
    if (
      !activeWorkspace ||
      !userAccessPerson?.user_id ||
      userAccessNewResetPwd.trim().length < 8
    ) {
      return;
    }
    setUserAccessSaving(true);
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/members/${userAccessPerson.user_id}/reset-password`,
        {
          new_password: userAccessNewResetPwd.trim(),
        }
      );
      setFeedback({
        type: "success",
        text: `Senha de acesso de ${userAccessPerson.name} redefinida com sucesso!`,
      });
      setUserAccessNewResetPwd("");
      setUserAccessPerson(null);
    } catch (err: any) {
      setFeedback({
        type: "error",
        text:
          err?.response?.data?.message ||
          err?.response?.data?.detail ||
          "Não foi possível redefinir a senha deste usuário.",
      });
    } finally {
      setUserAccessSaving(false);
    }
  };

  const handleRevokePersonUserAccess = async () => {
    if (!activeWorkspace || !userAccessPerson?.user_id) return;
    setUserAccessSaving(true);
    setFeedback(null);
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/members/${userAccessPerson.user_id}`
      );
      setFeedback({
        type: "success",
        text: `Acesso de usuário de ${userAccessPerson.name} revogado. O cadastro da Pessoa foi mantido.`,
      });
      setUserAccessPerson(null);
      await fetchBootstrap();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text:
          err?.response?.data?.message ||
          err?.response?.data?.detail ||
          "Não foi possível revogar o acesso deste usuário.",
      });
    } finally {
      setUserAccessSaving(false);
    }
  };

  const editingPersonObj = useMemo(
    () => (form.id ? persons.find((p) => p.id === form.id) || null : null),
    [form.id, persons]
  );

  // Listen to header buttons from parent View
  useEffect(() => {
    if (createTriggerCounter > 0) {
      setForm(makeEmptyForm(presetRole));
      setActiveTab("main");
      setModalOpen(true);
    }
  }, [createTriggerCounter, presetRole]);

  const handleGenerateInviteLink = useCallback(async () => {
    if (!activeWorkspace) return;
    try {
      const res = await AXIOS_INSTANCE.post<PessoasInviteRead>(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/invites`,
        {
          default_role: presetRole || "customer",
        }
      );
      setInviteResult(res.data);
      setInviteCopied(false);
      setInviteModalOpen(true);
    } catch {
      setFeedback({ type: "error", text: "Erro ao gerar link temporário de auto-cadastro." });
    }
  }, [activeWorkspace, presetRole]);

  useEffect(() => {
    if (inviteTriggerCounter > 0) {
      handleGenerateInviteLink();
    }
  }, [inviteTriggerCounter, handleGenerateInviteLink]);

  const filteredPersons = useMemo(() => {
    return persons.filter((p) => {
      if (presetRole === "customer" && !p.is_customer) return false;
      if (presetRole === "supplier" && !p.is_supplier) return false;
      if (presetRole === "employee" && !p.is_employee) return false;
      if (presetRole === "contact" && !p.is_contact) return false;

      if (filterType !== "all" && p.person_type !== filterType) return false;
      if (filterStatus !== "all" && p.status !== filterStatus) return false;
      if (filterGroup !== "all" && !p.group_ids.includes(filterGroup)) return false;

      if (!presetRole && filterRole !== "all") {
        const def = PERSON_ROLE_DEFINITIONS.find((r) => r.filterValue === filterRole);
        if (def && !p[def.key]) return false;
      }

      if (search.trim()) {
        const q = search.trim().toLowerCase();
        const qDigits = onlyDigits(q);
        const hay = [
          p.name,
          p.profile_name,
          p.doc_num,
          p.ct_main_email,
          p.ct_mobile_phone,
          p.ct_whatsapp_phone,
          p.addr_city,
          `#${p.code}`,
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();

        const matchesText = hay.includes(q);
        const matchesDigits = qDigits.length >= 3 && onlyDigits(hay).includes(qDigits);
        if (!matchesText && !matchesDigits) return false;
      }

      return true;
    });
  }, [persons, presetRole, filterType, filterStatus, filterGroup, filterRole, search]);

  // Auto-detect PF / PJ on CPF/CNPJ change and enrich via BrasilAPI
  const handleDocChange = (rawVal: string) => {
    const digits = onlyDigits(rawVal).slice(0, 14);
    let nextType: "PF" | "PJ" | "ND" = form.person_type;
    if (digits.length === 11) nextType = "PF";
    else if (digits.length === 14) nextType = "PJ";
    else if (digits.length === 0) nextType = "ND";

    setForm((prev) => ({
      ...prev,
      doc_num: digits.length === 11 || digits.length === 14 ? formatCpfCnpj(digits) : rawVal,
      person_type: nextType,
    }));
  };

  const handleEnrichCnpj = async (overrideDoc?: string) => {
    const digits = onlyDigits(overrideDoc ?? form.doc_num);
    if (digits.length !== 14) {
      setFeedback({
        type: "error",
        text: "Informe um CNPJ válido com 14 dígitos para consultar na BrasilAPI.",
      });
      return;
    }
    setEnrichingCnpj(true);
    try {
      const res = await AXIOS_INSTANCE.get(`/api/v1/brasilapi/cnpj/${digits}`);
      const d = res.data;
      setForm((prev) => ({
        ...prev,
        doc_num: formatCpfCnpj(digits),
        person_type: "PJ",
        name: d.razao_social || prev.name,
        profile_name: d.nome_fantasia || d.razao_social || prev.profile_name,
        pj_foundation_date_br: d.data_inicio_atividade
          ? isoToBrDate(d.data_inicio_atividade)
          : prev.pj_foundation_date_br,
        pj_cnae: d.cnae_fiscal_descricao || prev.pj_cnae,
        ct_main_email: d.email || prev.ct_main_email,
        ct_mobile_phone: d.ddd_telefone_1 ? formatPhoneBr(d.ddd_telefone_1) : prev.ct_mobile_phone,
        ct_whatsapp_phone: d.ddd_telefone_1
          ? formatPhoneBr(d.ddd_telefone_1)
          : prev.ct_whatsapp_phone,
        addr_postcode: d.cep || prev.addr_postcode,
        addr_street: d.logradouro || prev.addr_street,
        addr_number: d.numero || prev.addr_number,
        addr_complement: d.complemento || prev.addr_complement,
        addr_neighborhood: d.bairro || prev.addr_neighborhood,
        addr_city: d.municipio || prev.addr_city,
        addr_state: d.uf || prev.addr_state,
      }));
      setFeedback({
        type: "success",
        text: `Dados empresariais de ${d.razao_social || digits} preenchidos via BrasilAPI!`,
      });
    } catch {
      setFeedback({
        type: "error",
        text: "Não foi possível consultar o CNPJ na BrasilAPI no momento.",
      });
    } finally {
      setEnrichingCnpj(false);
    }
  };

  const handleEnrichCep = async (overrideCep?: string) => {
    const digits = onlyDigits(overrideCep ?? form.addr_postcode);
    if (digits.length !== 8) return;
    setEnrichingCep(true);
    try {
      const res = await AXIOS_INSTANCE.get(`/api/v1/brasilapi/cep/${digits}`);
      const d = res.data;
      setForm((prev) => ({
        ...prev,
        addr_postcode: `${digits.slice(0, 5)}-${digits.slice(5, 8)}`,
        addr_street: d.street || prev.addr_street,
        addr_neighborhood: d.neighborhood || prev.addr_neighborhood,
        addr_city: d.city || prev.addr_city,
        addr_state: d.state || prev.addr_state,
      }));
    } catch {
      // Silencioso no blur se CEP não encontrado
    } finally {
      setEnrichingCep(false);
    }
  };

  const handleSavePerson = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace) return;
    if (!form.name.trim()) {
      setFeedback({ type: "error", text: "Informe o Nome Completo ou Razão Social." });
      return;
    }
    setSaving(true);
    setFeedback(null);
    const payload = {
      name: form.name.trim(),
      profile_name: form.profile_name.trim() || null,
      doc_num: onlyDigits(form.doc_num) || null,
      person_type: form.person_type,
      status: form.status,
      register_date: brToIsoDate(form.register_date_br) || undefined,
      pf_rg: form.pf_rg.trim() || null,
      pf_birth_date: brToIsoDate(form.pf_birth_date_br),
      pf_gender: form.pf_gender || null,
      mother_name: form.mother_name.trim() || null,
      father_name: form.father_name.trim() || null,
      place_of_birth: form.place_of_birth.trim() || null,
      education_level: form.education_level || null,
      marital_status: form.marital_status || null,
      pj_state_number: form.pj_state_number.trim() || null,
      pj_city_number: form.pj_city_number.trim() || null,
      pj_foundation_date: brToIsoDate(form.pj_foundation_date_br),
      pj_cnae: form.pj_cnae.trim() || null,
      ct_main_email: form.ct_main_email.trim() || null,
      ct_website_url: form.ct_website_url.trim() || null,
      ct_mobile_phone: form.ct_mobile_phone.trim() || null,
      ct_whatsapp_phone: (form.ct_whatsapp_phone || form.ct_mobile_phone).trim() || null,
      ct_landline_phone: form.ct_landline_phone.trim() || null,
      addr_postcode: form.addr_postcode.trim() || null,
      addr_street: form.addr_street.trim() || null,
      addr_number: form.addr_number.trim() || null,
      addr_complement: form.addr_complement.trim() || null,
      addr_neighborhood: form.addr_neighborhood.trim() || null,
      addr_city: form.addr_city.trim() || null,
      addr_state: form.addr_state.trim().toUpperCase() || null,
      addr_ibge_code: form.addr_ibge_code.trim() || null,
      is_customer: form.is_customer,
      is_supplier: form.is_supplier,
      is_employee: form.is_employee,
      is_outsourced: form.is_outsourced,
      is_seller: form.is_seller,
      is_driver: form.is_driver,
      is_carrier: form.is_carrier,
      is_requester: form.is_requester,
      is_user: form.is_user,
      is_contact: form.is_contact,
      notes: form.notes.trim() || null,
      group_ids: form.group_ids,
    };

    try {
      if (form.id) {
        await AXIOS_INSTANCE.put(
          `/api/v1/workspaces/${activeWorkspace.id}/pessoas/items/${form.id}`,
          payload
        );
        setFeedback({
          type: "success",
          text: `Cadastro de "${form.name}" atualizado e sincronizado com Finanças e Conversa!`,
        });
      } else {
        await AXIOS_INSTANCE.post(
          `/api/v1/workspaces/${activeWorkspace.id}/pessoas/items`,
          payload
        );
        setFeedback({
          type: "success",
          text: `Cadastro de "${form.name}" criado com sucesso!`,
        });
      }
      setModalOpen(false);
      await fetchBootstrap();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Erro ao salvar cadastro da pessoa.",
      });
    } finally {
      setSaving(false);
    }
  };

  const handleOpenEdit = (person: PessoasPerson) => {
    setForm(personToForm(person));
    setActiveTab("main");
    setModalOpen(true);
  };

  const handleDeleteOrTrash = async (person: PessoasPerson, permanent = false) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/items/${person.id}?permanent=${permanent}`
      );
      setFeedback({
        type: "success",
        text: permanent
          ? `Registro de "${person.name}" excluído permanentemente.`
          : `"${person.name}" movido para a Lixeira.`,
      });
      await fetchBootstrap();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Não foi possível excluir o registro.",
      });
    }
  };

  const handleRestorePerson = async (person: PessoasPerson) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/items/${person.id}/restore`
      );
      setFeedback({
        type: "success",
        text: `Cadastro de "${person.name}" restaurado da Lixeira com sucesso!`,
      });
      await fetchBootstrap();
    } catch {
      setFeedback({ type: "error", text: "Erro ao restaurar pessoa da Lixeira." });
    }
  };

  const handleOpenMoveModal = async (person: PessoasPerson) => {
    if (!activeWorkspace) return;
    setMoveModalPerson(person);
    setMoveTargetId("");
    setMoveSelectedKeys(["financas_entries", "whatsapp_contact", "groups", "roles"]);
    setMoveTrashSource(true);
    try {
      const res = await AXIOS_INSTANCE.get<PessoasDependenciesResponse>(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/items/${person.id}/dependencies`
      );
      setMoveDeps(res.data);
    } catch {
      setMoveDeps(null);
    }
  };

  const handleConfirmMove = async () => {
    if (!activeWorkspace || !moveModalPerson || !moveTargetId) return;
    setMovingSubmitting(true);
    try {
      const res = await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/pessoas/items/${moveModalPerson.id}/move`,
        {
          target_person_id: moveTargetId,
          move_keys: moveSelectedKeys,
          trash_source: moveTrashSource,
        }
      );
      const r = res.data;
      setFeedback({
        type: "success",
        text: `Recursos unificados com sucesso (${r.moved_financial_entries} título(s) financeiro(s), ${r.moved_groups} grupo(s))!`,
      });
      setMoveModalPerson(null);
      await fetchBootstrap();
    } catch (err: any) {
      setFeedback({
        type: "error",
        text: err?.response?.data?.detail || "Erro ao transferir recursos entre pessoas.",
      });
    } finally {
      setMovingSubmitting(false);
    }
  };

  const toggleGroupInForm = (groupId: string) => {
    setForm((prev) => ({
      ...prev,
      group_ids: prev.group_ids.includes(groupId)
        ? prev.group_ids.filter((id) => id !== groupId)
        : [...prev.group_ids, groupId],
    }));
  };

  return (
    <div className="space-y-4">
      {/* Feedback Alert */}
      {feedback && (
        <div
          className={`flex items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-xs ${
            feedback.type === "success"
              ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
              : "border-destructive/40 bg-destructive/10 text-destructive"
          }`}
        >
          <span>{feedback.text}</span>
          <button
            type="button"
            onClick={() => setFeedback(null)}
            className="opacity-70 hover:opacity-100"
          >
            <IconX size={14} />
          </button>
        </div>
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3">
        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Pessoas Ativas
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-foreground">{kpis.total_active}</span>
            <span className="text-[11px] text-muted-foreground">
              PF: {kpis.pf_count} · PJ: {kpis.pj_count}
            </span>
          </div>
        </div>

        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Clientes
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-sky-600 dark:text-sky-400">
              {kpis.customers_count}
            </span>
            <span className="text-[11px] text-muted-foreground">Contas a Receber</span>
          </div>
        </div>

        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Fornecedores
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-amber-600 dark:text-amber-400">
              {kpis.suppliers_count}
            </span>
            <span className="text-[11px] text-muted-foreground">Contas a Pagar</span>
          </div>
        </div>

        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Colaboradores
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-indigo-600 dark:text-indigo-400">
              {kpis.employees_count}
            </span>
            <span className="text-[11px] text-muted-foreground">
              Usuários: {kpis.users_count ?? 0}
            </span>
          </div>
        </div>

        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Sinc. Finanças & Contatos
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-emerald-600 dark:text-emerald-400">
              {kpis.financas_linked_count}
            </span>
            <span className="text-[11px] text-muted-foreground">
              Contatos: {kpis.contacts_count ?? kpis.whatsapp_linked_count}
            </span>
          </div>
        </div>

        <div className="rounded-lg border border-border bg-card p-3.5 shadow-2xs">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Grupos & Lixeira
          </div>
          <div className="mt-1 flex items-baseline justify-between">
            <span className="text-xl font-bold text-foreground">{kpis.groups_count}</span>
            <span className="text-[11px] text-muted-foreground">
              Lixeira: {kpis.total_trashed}
            </span>
          </div>
        </div>
      </div>

      {/* Canonical Filters Bar */}
      <ListingFilters
        searchValue={search}
        onSearchChange={setSearch}
        searchPlaceholder="Buscar por nome, CPF/CNPJ, telefone, e-mail ou cidade..."
        leftSlot={
          <div className="flex flex-wrap items-center gap-2">
            <div className="w-36">
              <SearchableSelect
                value={filterType}
                onChange={setFilterType}
                options={[
                  { value: "all", label: "Tipo: Todos" },
                  { value: "PF", label: "Pessoa Física (PF)" },
                  { value: "PJ", label: "Pessoa Jurídica (PJ)" },
                  { value: "ND", label: "Não Definido (ND)" },
                ]}
                placeholder="Tipo"
              />
            </div>

            {!presetRole && (
              <div className="w-48">
                <SearchableSelect
                  value={filterRole}
                  onChange={setFilterRole}
                  options={[
                    { value: "all", label: "Papel: Todos os Papéis" },
                    ...PERSON_ROLE_DEFINITIONS.map((r) => ({
                      value: r.filterValue,
                      label: r.label,
                    })),
                  ]}
                  placeholder="Papel no Sistema"
                />
              </div>
            )}

            <div className="w-48">
              <SearchableSelect
                value={filterGroup}
                onChange={setFilterGroup}
                options={[
                  { value: "all", label: "Grupo: Todos os Grupos" },
                  ...groups.map((g) => ({
                    value: g.id,
                    label: `${g.name} (${g.members_count})`,
                  })),
                ]}
                placeholder="Grupo de Pessoas"
              />
            </div>

            <div className="w-36">
              <SearchableSelect
                value={filterStatus}
                onChange={setFilterStatus}
                options={[
                  { value: "all", label: "Status: Todos" },
                  { value: "active", label: "Ativos" },
                  { value: "inactive", label: "Inativos" },
                  { value: "blocked", label: "Bloqueados" },
                ]}
                placeholder="Status"
              />
            </div>
          </div>
        }
        rightSlot={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant={showTrashed ? "default" : "outline"}
              onClick={() => setShowTrashed((prev) => !prev)}
              title={showTrashed ? "Voltar para Pessoas Ativas" : "Visualizar Lixeira"}
            >
              <IconTrash size={15} className="mr-1.5" />
              {showTrashed
                ? `Na Lixeira (${kpis.total_trashed})`
                : `Lixeira (${kpis.total_trashed})`}
            </Button>

            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={fetchBootstrap}
              title="Atualizar listagem"
            >
              <IconRefresh size={15} className={loading ? "animate-spin" : ""} />
            </Button>
          </div>
        }
      />

      {/* Main DataTableCard */}
      <DataTableCard>
        {filteredPersons.length === 0 && !loading ? (
          <EmptyState
            icon={<IconUsers className="h-5 w-5" />}
            title={showTrashed ? "Nenhum registro na Lixeira" : "Nenhuma pessoa encontrada"}
            description="Ajuste os filtros ou cadastre uma nova pessoa física ou jurídica."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold w-16">ID</th>
                  <th className="px-4 py-3 font-semibold">Nome / Razão Social</th>
                  <th className="px-4 py-3 font-semibold">CPF / CNPJ</th>
                  <th className="px-4 py-3 font-semibold">Contatos & WhatsApp</th>
                  <th className="px-4 py-3 font-semibold">Papéis & Vínculos</th>
                  <th className="px-4 py-3 font-semibold">Cidade / UF</th>
                  <th className="px-4 py-3 font-semibold w-28">
                    {showTrashed ? "Exclusão" : "Status"}
                  </th>
                  <th className="px-4 py-3 text-right font-semibold w-16">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {filteredPersons.map((p) => {
                  const activeRoles = PERSON_ROLE_DEFINITIONS.filter((r) => p[r.key]);
                  const waUrl = buildWhatsAppUrl(p.ct_whatsapp_phone || p.ct_mobile_phone);
                  return (
                    <tr key={p.id} className="hover:bg-muted/30">
                      <td className="px-4 py-3 font-mono text-xs text-muted-foreground">
                        #{p.code}
                      </td>

                      <td className="px-4 py-3">
                        <div className="font-semibold text-foreground text-xs">{p.name}</div>
                        {p.profile_name && p.profile_name !== p.name && (
                          <div className="text-[11px] text-muted-foreground">{p.profile_name}</div>
                        )}
                        {p.groups.length > 0 && (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {p.groups.map((g) => (
                              <span
                                key={g.id}
                                className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium bg-muted text-muted-foreground"
                              >
                                <span
                                  className="h-1.5 w-1.5 rounded-full"
                                  style={{ backgroundColor: g.color }}
                                />
                                {g.name}
                              </span>
                            ))}
                          </div>
                        )}
                      </td>

                      <td className="px-4 py-3">
                        <div className="font-mono text-xs text-foreground">
                          {formatCpfCnpj(p.doc_num)}
                        </div>
                        <div className="text-[10px] font-semibold uppercase text-muted-foreground">
                          {p.person_type === "PF"
                            ? "Pessoa Física (PF)"
                            : p.person_type === "PJ"
                              ? "Pessoa Jurídica (PJ)"
                              : "Não Definido"}
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <div className="space-y-0.5 text-xs">
                          {(p.ct_whatsapp_phone || p.ct_mobile_phone) && (
                            <div className="flex items-center gap-1.5">
                              <span className="font-mono text-foreground">
                                {formatPhoneBr(p.ct_whatsapp_phone || p.ct_mobile_phone)}
                              </span>
                              {waUrl && (
                                <a
                                  href={waUrl}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-emerald-600 hover:text-emerald-500"
                                  title="Abrir conversa no WhatsApp"
                                >
                                  <IconBrandWhatsapp size={14} />
                                </a>
                              )}
                            </div>
                          )}
                          {p.ct_main_email && (
                            <div className="text-[11px] text-muted-foreground truncate max-w-[200px]">
                              {p.ct_main_email}
                            </div>
                          )}
                          {p.whatsapp_contact_name && (
                            <div className="text-[10px] text-emerald-600 dark:text-emerald-400">
                              Conversa: {p.whatsapp_contact_name}
                            </div>
                          )}
                        </div>
                      </td>

                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-1">
                          {activeRoles.length === 0 ? (
                            <span className="text-[11px] text-muted-foreground">—</span>
                          ) : (
                            activeRoles.map((r) => (
                              <span
                                key={r.key}
                                className="inline-flex items-center rounded border border-border bg-muted/40 px-1.5 py-0.5 text-[10px] font-medium text-foreground"
                              >
                                {r.shortLabel}
                              </span>
                            ))
                          )}
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-2 text-[10px] text-muted-foreground">
                          {p.user_id && !showTrashed && (
                            <button
                              type="button"
                              onClick={() => void handleOpenUserAccessModal(p)}
                              className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 font-medium transition-colors ${
                                p.access_suspended
                                  ? "border-destructive/40 bg-destructive/10 text-destructive hover:bg-destructive/15"
                                  : "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 hover:bg-emerald-500/15"
                              }`}
                              title={`Credenciais vinculadas (${p.user_email || "usuário"}) — clique para gerenciar papel RBAC ou senha`}
                            >
                              <IconShieldCheck size={11} />
                              <span>
                                {p.access_suspended
                                  ? "Acesso Suspenso"
                                  : p.workspace_role_label || p.workspace_role || "Usuário"}
                              </span>
                            </button>
                          )}
                          {p.financial_entries_count > 0 && (
                            <span>{p.financial_entries_count} título(s) no Finanças</span>
                          )}
                          {(p.documents_count || 0) > 0 && (
                            <button
                              type="button"
                              onClick={() => {
                                setForm(personToForm(p));
                                setActiveTab("documents");
                                setModalOpen(true);
                              }}
                              className="inline-flex items-center gap-1 rounded border border-primary/30 bg-primary/8 px-1.5 py-0.5 font-medium text-primary hover:bg-primary/15"
                              title="Ver documentos e arquivos vinculados a esta pessoa"
                            >
                              <IconPaperclip size={11} />
                              <span>{p.documents_count} doc(s)</span>
                            </button>
                          )}
                        </div>
                      </td>

                      <td className="px-4 py-3 text-xs text-muted-foreground">
                        {p.addr_city
                          ? `${p.addr_city}${p.addr_state ? ` / ${p.addr_state}` : ""}`
                          : "—"}
                      </td>

                      <td className="px-4 py-3">
                        {showTrashed ? (
                          <div className="text-[11px] text-destructive">
                            <div className="font-medium">{p.deleted_by_name || "Operador"}</div>
                            {p.deleted_at && (
                              <div className="text-[10px] opacity-80">
                                {isoToBrDate(p.deleted_at)}
                              </div>
                            )}
                          </div>
                        ) : (
                          <span
                            className={`inline-flex items-center gap-1.5 text-xs font-medium ${
                              p.status === "active"
                                ? "text-emerald-600 dark:text-emerald-400"
                                : p.status === "blocked"
                                  ? "text-destructive"
                                  : "text-muted-foreground"
                            }`}
                          >
                            <span
                              className={`h-1.5 w-1.5 rounded-full ${
                                p.status === "active"
                                  ? "bg-emerald-500"
                                  : p.status === "blocked"
                                    ? "bg-destructive"
                                    : "bg-muted-foreground"
                              }`}
                            />
                            {p.status === "active"
                              ? "Ativo"
                              : p.status === "blocked"
                                ? "Bloqueado"
                                : "Inativo"}
                          </span>
                        )}
                      </td>

                      <td className="px-4 py-3 text-right">
                        <ActionMenu align="right" title={`Ações de ${p.name}`}>
                          {showTrashed ? (
                            <>
                              <ActionMenuItem
                                icon={<IconRotateClockwise className="h-4 w-4" />}
                                onClick={() => handleRestorePerson(p)}
                              >
                                Restaurar da Lixeira
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconArrowsExchange className="h-4 w-4" />}
                                onClick={() => handleOpenMoveModal(p)}
                              >
                                Mover / Unificar Recursos
                              </ActionMenuItem>
                              <ActionMenuSeparator />
                              <ActionMenuItem
                                variant="danger"
                                icon={<IconTrash className="h-4 w-4" />}
                                onClick={() => handleDeleteOrTrash(p, true)}
                              >
                                Excluir Definitivamente
                              </ActionMenuItem>
                            </>
                          ) : (
                            <>
                              <ActionMenuItem
                                icon={<IconEdit className="h-4 w-4" />}
                                onClick={() => handleOpenEdit(p)}
                              >
                                Editar Cadastro
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={
                                  p.user_id ? (
                                    <IconShieldCheck className="h-4 w-4" />
                                  ) : (
                                    <IconUserPlus className="h-4 w-4" />
                                  )
                                }
                                onClick={() => void handleOpenUserAccessModal(p)}
                              >
                                {p.user_id
                                  ? "Gerenciar Usuário de Acesso"
                                  : "Criar Usuário de Acesso"}
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconPaperclip className="h-4 w-4" />}
                                onClick={() => {
                                  setForm(personToForm(p));
                                  setActiveTab("documents");
                                  setModalOpen(true);
                                }}
                              >
                                Documentos & Arquivos ({p.documents_count || 0})
                              </ActionMenuItem>
                              <ActionMenuItem
                                icon={<IconArrowsExchange className="h-4 w-4" />}
                                onClick={() => handleOpenMoveModal(p)}
                              >
                                Mover / Unificar Recursos
                              </ActionMenuItem>
                              <ActionMenuSeparator />
                              <ActionMenuItem
                                variant="danger"
                                icon={<IconTrash className="h-4 w-4" />}
                                onClick={() => handleDeleteOrTrash(p, false)}
                              >
                                Mover para Lixeira
                              </ActionMenuItem>
                            </>
                          )}
                        </ActionMenu>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </DataTableCard>

      {/* =====================================================================
          MODAL DE CADASTRO COMPLETO DE PESSOA (4 ABAS CANÔNICAS:
          1. Principal | 2. Documentos PF/PJ | 3. Contatos | 4. Endereço)
         ===================================================================== */}
      {modalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4"
        >
          <div className="w-full max-w-4xl max-h-[92vh] rounded-xl border border-border bg-card text-card-foreground shadow-2xl flex flex-col overflow-hidden">
            {/* Modal Header */}
            <div className="flex items-center justify-between border-b border-border px-6 py-4 bg-muted/20">
              <div>
                <h2 className="text-base font-bold text-foreground">
                  {form.id ? `Editar Pessoa — ${form.name}` : "Novo Cadastro de Pessoa (PF / PJ)"}
                </h2>
                <p className="text-xs text-muted-foreground">
                  Cadastro Único Mestre sincronizado automaticamente com Finanças e Conversa.
                </p>
              </div>
              <div className="flex items-center gap-2">
                {!form.id && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={handleGenerateInviteLink}
                    title="Gerar link temporário de 24h para auto-cadastro externo"
                  >
                    <IconLink size={14} className="mr-1.5" />
                    Link de Auto-Cadastro
                  </Button>
                )}
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="rounded-md p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                  <IconX size={18} />
                </button>
              </div>
            </div>

            {/* 4 Tabs Navigation Header */}
            <div className="flex items-center gap-1 border-b border-border bg-background px-6 pt-2">
              <button
                type="button"
                onClick={() => setActiveTab("main")}
                className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2.5 text-xs font-semibold transition-colors ${
                  activeTab === "main"
                    ? "border-primary text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                <IconUser size={15} />
                1. Principal & Papéis
              </button>

              <button
                type="button"
                onClick={() => setActiveTab("documents")}
                className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2.5 text-xs font-semibold transition-colors ${
                  activeTab === "documents"
                    ? "border-primary text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                <IconIdBadge2 size={15} />
                2. Documentos ({form.person_type})
              </button>

              <button
                type="button"
                onClick={() => setActiveTab("contact")}
                className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2.5 text-xs font-semibold transition-colors ${
                  activeTab === "contact"
                    ? "border-primary text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                <IconPhone size={15} />
                3. Contatos & WhatsApp
              </button>

              <button
                type="button"
                onClick={() => setActiveTab("address")}
                className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2.5 text-xs font-semibold transition-colors ${
                  activeTab === "address"
                    ? "border-primary text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                <IconMapPin size={15} />
                4. Endereço (BrasilAPI)
              </button>
            </div>

            {/* Modal Body */}
            <form onSubmit={handleSavePerson} className="flex-1 overflow-y-auto p-6 space-y-5">
              {/* TAB 1: PRINCIPAL */}
              {activeTab === "main" && (
                <div className="space-y-5">
                  <div className="rounded-lg border border-border p-4 space-y-4">
                    <div className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                      Identificação Principal
                    </div>

                    <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                      <div className="md:col-span-4">
                        <label className="block font-normal text-muted-foreground text-xs mb-1">
                          CPF / CNPJ (Auto PF/PJ)
                        </label>
                        <div className="flex items-center gap-1.5">
                          <ClearableInput
                            value={form.doc_num}
                            onChange={(e) => handleDocChange(e.target.value)}
                            onClear={() => handleDocChange("")}
                            onBlur={() => {
                              const d = onlyDigits(form.doc_num);
                              if (d.length === 14 && !form.id && !form.name) {
                                handleEnrichCnpj(d);
                              }
                            }}
                            placeholder="000.000.000-00 ou CNPJ"
                          />
                          {onlyDigits(form.doc_num).length === 14 && (
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => handleEnrichCnpj()}
                              disabled={enrichingCnpj}
                              title="Consultar dados empresariais na BrasilAPI"
                            >
                              <IconSparkles size={14} />
                            </Button>
                          )}
                        </div>
                      </div>

                      <div className="md:col-span-3">
                        <label className="block font-normal text-muted-foreground text-xs mb-1">Natureza</label>
                        <SearchableSelect
                          value={form.person_type}
                          onChange={(val) =>
                            setForm((prev) => ({
                              ...prev,
                              person_type: (val as "PF" | "PJ" | "ND") || "PF",
                            }))
                          }
                          options={[
                            { value: "PF", label: "Pessoa Física (PF)" },
                            { value: "PJ", label: "Pessoa Jurídica (PJ)" },
                            { value: "ND", label: "Não Definido (ND)" },
                          ]}
                        />
                      </div>

                      <div className="md:col-span-3">
                        <label className="block font-normal text-muted-foreground text-xs mb-1">Status</label>
                        <SearchableSelect
                          value={form.status}
                          onChange={(val) =>
                            setForm((prev) => ({
                              ...prev,
                              status: (val as "active" | "inactive" | "blocked") || "active",
                            }))
                          }
                          options={[
                            { value: "active", label: "Ativo" },
                            { value: "inactive", label: "Inativo" },
                            { value: "blocked", label: "Bloqueado" },
                          ]}
                        />
                      </div>

                      <div className="md:col-span-2">
                        <label className="block font-normal text-muted-foreground text-xs mb-1">Data Cadastro</label>
                        <MaskedInput
                          mask="date"
                          value={form.register_date_br}
                          onChange={(e) =>
                            setForm((prev) => ({ ...prev, register_date_br: e.target.value }))
                          }
                          placeholder="DD/MM/AAAA"
                        />
                      </div>

                      <div className="md:col-span-7">
                        <label className="block font-normal text-muted-foreground text-xs mb-1">
                          Nome Completo / Razão Social <span className="text-destructive">*</span>
                        </label>
                        <ClearableInput
                          value={form.name}
                          onChange={(e) => setForm((prev) => ({ ...prev, name: e.target.value }))}
                          onClear={() => setForm((prev) => ({ ...prev, name: "" }))}
                          placeholder="Nome civil completo ou razão social da empresa"
                          required
                        />
                      </div>

                      <div className="md:col-span-5">
                        <label className="block font-normal text-muted-foreground text-xs mb-1">
                          Nome de Perfil / Nome Fantasia
                        </label>
                        <ClearableInput
                          value={form.profile_name}
                          onChange={(e) =>
                            setForm((prev) => ({ ...prev, profile_name: e.target.value }))
                          }
                          onClear={() => setForm((prev) => ({ ...prev, profile_name: "" }))}
                          placeholder="Nome usual, comercial ou apelido"
                        />
                      </div>
                    </div>
                  </div>

                  {/* 9 Papéis Identificados no Sistema */}
                  <div className="rounded-lg border border-border p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        Papéis Atribuídos no Sistema (Sincronização Automática)
                      </span>
                      <span className="text-[11px] text-muted-foreground">
                        Cliente/Fornecedor sincronizam automaticamente com o App Finanças
                      </span>
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                      {PERSON_ROLE_DEFINITIONS.map((roleDef) => {
                        const checked = form[roleDef.key];
                        return (
                          <label
                            key={roleDef.key}
                            className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 cursor-pointer text-xs transition-colors ${
                              checked
                                ? "border-primary/50 bg-primary/5 font-semibold text-foreground"
                                : "border-border bg-background text-muted-foreground hover:text-foreground"
                            }`}
                          >
                            <span>{roleDef.label}</span>
                            <Switch
                              checked={checked}
                              onCheckedChange={(val) =>
                                setForm((prev) => ({ ...prev, [roleDef.key]: val }))
                              }
                            />
                          </label>
                        );
                      })}
                    </div>

                    {editingPersonObj && (
                      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-muted/20 px-3.5 py-2.5 text-xs">
                        <div className="flex items-center gap-2.5">
                          <IconShieldCheck
                            size={16}
                            className={
                              editingPersonObj.user_id
                                ? editingPersonObj.access_suspended
                                  ? "text-destructive"
                                  : "text-emerald-600 dark:text-emerald-400"
                                : "text-muted-foreground"
                            }
                          />
                          <div>
                            <div className="font-semibold text-foreground">
                              {editingPersonObj.user_id
                                ? `Usuário Vinculado: ${editingPersonObj.user_email || editingPersonObj.ct_main_email || "Conta ativa"}`
                                : "Sem credencial de acesso ao Workspace"}
                            </div>
                            <div className="text-[11px] text-muted-foreground">
                              {editingPersonObj.user_id
                                ? `Papel RBAC: ${editingPersonObj.workspace_role_label || editingPersonObj.workspace_role || "Membro"}${
                                    editingPersonObj.access_suspended
                                      ? " · Acesso suspenso (Pessoa bloqueada/inativa)"
                                      : ""
                                  }`
                                : "Provisione login com senha inicial ou envie convite de 7 dias em Pessoas › Usuários."}
                            </div>
                          </div>
                        </div>

                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => {
                            const target = editingPersonObj;
                            setModalOpen(false);
                            void handleOpenUserAccessModal(target);
                          }}
                        >
                          {editingPersonObj.user_id ? (
                            <>
                              <IconShieldCheck size={14} className="mr-1.5" />
                              Gerenciar Credenciais / RBAC
                            </>
                          ) : (
                            <>
                              <IconUserPlus size={14} className="mr-1.5" />
                              Criar Usuário de Acesso
                            </>
                          )}
                        </Button>
                      </div>
                    )}
                  </div>

                  {/* Grupos Vinculados */}
                  <div className="rounded-lg border border-border p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        Grupos de Pessoas Vinculados
                      </span>
                      <span className="text-[11px] text-muted-foreground">
                        Gerencie grupos no Menu Drawer (Cadastros Auxiliares)
                      </span>
                    </div>

                    {groups.length === 0 ? (
                      <div className="text-xs text-muted-foreground">
                        Nenhum grupo cadastrado ainda.
                      </div>
                    ) : (
                      <div className="flex flex-wrap gap-2">
                        {groups.map((grp) => {
                          const selected = form.group_ids.includes(grp.id);
                          return (
                            <button
                              key={grp.id}
                              type="button"
                              onClick={() => toggleGroupInForm(grp.id)}
                              className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs transition-all ${
                                selected
                                  ? "border-primary bg-primary/10 font-semibold text-primary"
                                  : "border-border bg-background text-muted-foreground hover:text-foreground"
                              }`}
                            >
                              <span
                                className="h-2 w-2 rounded-full"
                                style={{ backgroundColor: grp.color }}
                              />
                              <span>{grp.name}</span>
                              {selected && <IconCheck size={13} />}
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* TAB 2: DOCUMENTOS PF / PJ */}
              {activeTab === "documents" && (
                <div className="space-y-5">
                  {form.person_type !== "PJ" && (
                    <div className="rounded-lg border border-border p-4 space-y-4">
                      <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        <IconIdBadge2 size={15} className="text-primary" />
                        <span>Documentos e Dados de Pessoa Física (PF)</span>
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                        <div className="md:col-span-3">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">RG</label>
                          <ClearableInput
                            value={form.pf_rg}
                            onChange={(e) => setForm((p) => ({ ...p, pf_rg: e.target.value }))}
                            onClear={() => setForm((p) => ({ ...p, pf_rg: "" }))}
                            placeholder="Número do RG"
                          />
                        </div>

                        <div className="md:col-span-3">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            Data de Nascimento
                          </label>
                          <MaskedInput
                            mask="date"
                            value={form.pf_birth_date_br}
                            onChange={(e) =>
                              setForm((p) => ({ ...p, pf_birth_date_br: e.target.value }))
                            }
                            placeholder="DD/MM/AAAA"
                          />
                        </div>

                        <div className="md:col-span-3">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">Gênero</label>
                          <SearchableSelect
                            value={form.pf_gender}
                            onChange={(val) => setForm((p) => ({ ...p, pf_gender: val }))}
                            options={[
                              { value: "", label: "Escolha..." },
                              { value: "Masculino", label: "Masculino" },
                              { value: "Feminino", label: "Feminino" },
                              { value: "Outro", label: "Outro" },
                              { value: "Preferiu não dizer", label: "Preferiu não dizer" },
                            ]}
                          />
                        </div>

                        <div className="md:col-span-3">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">Naturalidade</label>
                          <ClearableInput
                            value={form.place_of_birth}
                            onChange={(e) =>
                              setForm((p) => ({ ...p, place_of_birth: e.target.value }))
                            }
                            onClear={() => setForm((p) => ({ ...p, place_of_birth: "" }))}
                            placeholder="Cidade natal"
                          />
                        </div>

                        <div className="md:col-span-6">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            Grau de Instrução
                          </label>
                          <SearchableSelect
                            value={form.education_level}
                            onChange={(val) => setForm((p) => ({ ...p, education_level: val }))}
                            options={[
                              { value: "", label: "Escolha..." },
                              ...educationLevels.map((lvl) => ({ value: lvl, label: lvl })),
                            ]}
                          />
                        </div>

                        <div className="md:col-span-6">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">Estado Civil</label>
                          <SearchableSelect
                            value={form.marital_status}
                            onChange={(val) => setForm((p) => ({ ...p, marital_status: val }))}
                            options={[
                              { value: "", label: "Escolha..." },
                              ...maritalStatuses.map((ms) => ({ value: ms, label: ms })),
                            ]}
                          />
                        </div>

                        <div className="md:col-span-6">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">Nome da Mãe</label>
                          <ClearableInput
                            value={form.mother_name}
                            onChange={(e) =>
                              setForm((p) => ({ ...p, mother_name: e.target.value }))
                            }
                            onClear={() => setForm((p) => ({ ...p, mother_name: "" }))}
                            placeholder="Nome completo da mãe"
                          />
                        </div>

                        <div className="md:col-span-6">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">Nome do Pai</label>
                          <ClearableInput
                            value={form.father_name}
                            onChange={(e) =>
                              setForm((p) => ({ ...p, father_name: e.target.value }))
                            }
                            onClear={() => setForm((p) => ({ ...p, father_name: "" }))}
                            placeholder="Nome completo do pai"
                          />
                        </div>
                      </div>
                    </div>
                  )}

                  {form.person_type === "PJ" && (
                    <div className="rounded-lg border border-border p-4 space-y-4">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-muted-foreground">
                          <IconBuilding size={15} className="text-primary" />
                          <span>Informações Societárias e Fiscais (Pessoa Jurídica — PJ)</span>
                        </div>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => handleEnrichCnpj()}
                          disabled={enrichingCnpj}
                        >
                          <IconSparkles size={14} className="mr-1.5" />
                          {enrichingCnpj ? "Consultando..." : "Atualizar via BrasilAPI"}
                        </Button>
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                        <div className="md:col-span-4">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            Inscrição Estadual (IE)
                          </label>
                          <ClearableInput
                            value={form.pj_state_number}
                            onChange={(e) =>
                              setForm((p) => ({ ...p, pj_state_number: e.target.value }))
                            }
                            onClear={() => setForm((p) => ({ ...p, pj_state_number: "" }))}
                            placeholder="Número da IE ou ISENTO"
                          />
                        </div>

                        <div className="md:col-span-4">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            Inscrição Municipal (IM)
                          </label>
                          <ClearableInput
                            value={form.pj_city_number}
                            onChange={(e) =>
                              setForm((p) => ({ ...p, pj_city_number: e.target.value }))
                            }
                            onClear={() => setForm((p) => ({ ...p, pj_city_number: "" }))}
                            placeholder="Número da IM"
                          />
                        </div>

                        <div className="md:col-span-4">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            Data de Fundação
                          </label>
                          <MaskedInput
                            mask="date"
                            value={form.pj_foundation_date_br}
                            onChange={(e) =>
                              setForm((p) => ({ ...p, pj_foundation_date_br: e.target.value }))
                            }
                            placeholder="DD/MM/AAAA"
                          />
                        </div>

                        <div className="md:col-span-12">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            Atividade Econômica Principal (CNAE)
                          </label>
                          <ClearableInput
                            value={form.pj_cnae}
                            onChange={(e) => setForm((p) => ({ ...p, pj_cnae: e.target.value }))}
                            onClear={() => setForm((p) => ({ ...p, pj_cnae: "" }))}
                            placeholder="Descrição do CNAE principal"
                          />
                        </div>
                      </div>
                    </div>
                  )}

                  {/* SEÇÃO DE DOCUMENTOS E ARQUIVOS DIGITAIS VINCULADOS (Meus Arquivos / Compartilhados ↔ Pessoa) */}
                  <div className="rounded-lg border border-border p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-muted-foreground">
                          <IconPaperclip size={15} className="text-primary" />
                          <span>
                            Documentos e Arquivos Digitais Vinculados ({personFiles.length})
                          </span>
                        </div>
                        <p className="text-[11px] text-muted-foreground mt-0.5">
                          Arquivos em <strong>Meus Arquivos</strong> continuam privados ao seu usuário; arquivos em{" "}
                          <strong>Compartilhados</strong> ficam visíveis para a equipe autorizada.
                        </p>
                      </div>

                      {form.id && (
                        <div className="flex flex-wrap items-center gap-2">
                          <div className="w-48">
                            <SearchableSelect
                              value={uploadDocScope}
                              onChange={(val) =>
                                setUploadDocScope((val as "personal" | "shared") || "personal")
                              }
                              options={[
                                { value: "personal", label: "Destino: Meus Arquivos" },
                                { value: "shared", label: "Destino: Compartilhados" },
                              ]}
                            />
                          </div>
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => {
                              const next = !linkExistingOpen;
                              setLinkExistingOpen(next);
                              if (next) void fetchAvailableStorageFiles();
                            }}
                          >
                            <IconLink size={14} className="mr-1.5" />
                            Vincular Existente
                          </Button>
                          <Button
                            type="button"
                            size="sm"
                            onClick={() => {
                              setActivePersonDocFile(null);
                              setPersonAttachmentModalOpen(true);
                            }}
                          >
                            <IconUpload size={14} className="mr-1.5" />
                            + Enviar Documento
                          </Button>
                        </div>
                      )}
                    </div>

                    {!form.id ? (
                      <div className="rounded-lg border border-dashed border-border bg-muted/20 p-4 text-center text-xs text-muted-foreground">
                        Salve o cadastro desta pessoa primeiro para enviar ou vincular documentos digitais de{" "}
                        <strong>Meus Arquivos</strong> ou <strong>Compartilhados</strong>.
                      </div>
                    ) : (
                      <>
                        {linkExistingOpen && (
                          <div className="rounded-lg border border-primary/30 bg-primary/5 p-3 space-y-2.5">
                            <div className="text-xs font-semibold text-foreground">
                              Vincular arquivo existente de Meus Arquivos / Compartilhados a {form.name}
                            </div>
                            <div className="grid grid-cols-1 md:grid-cols-12 gap-2 items-end">
                              <div className="md:col-span-5">
                                <label className="block text-[11px] font-normal text-muted-foreground mb-1">
                                  Arquivo (Nome ou Código ARQ-XXXX)
                                </label>
                                <SearchableSelect
                                  value={selectedExistingFileId}
                                  onChange={setSelectedExistingFileId}
                                  placeholder="Pesquisar arquivo existente..."
                                  options={[
                                    { value: "", label: "Selecione um arquivo..." },
                                    ...availableStorageFiles
                                      .filter((af) => !personFiles.some((pf) => pf.id === af.id))
                                      .map((af) => ({
                                        value: af.id,
                                        label: `[${getFileCode(af)}] ${af.filename} (${
                                          (af.scope || "shared") === "personal"
                                            ? "Meus Arquivos"
                                            : "Compartilhados"
                                        })`,
                                      })),
                                  ]}
                                />
                              </div>
                              <div className="md:col-span-3">
                                <label className="block text-[11px] font-normal text-muted-foreground mb-1">
                                  Papel no Documento
                                </label>
                                <SearchableSelect
                                  value={existingFileRole}
                                  onChange={(val) => setExistingFileRole(val || "Titular")}
                                  options={PERSON_DOCUMENT_ROLE_OPTIONS}
                                />
                              </div>
                              <div className="md:col-span-2">
                                <label className="block text-[11px] font-normal text-muted-foreground mb-1">
                                  Validade (Opcional)
                                </label>
                                <MaskedInput
                                  mask="date"
                                  value={existingFileExpiresBr}
                                  onChange={(e) => setExistingFileExpiresBr(e.target.value)}
                                  placeholder="DD/MM/AAAA"
                                />
                              </div>
                              <div className="md:col-span-2 flex items-center gap-1.5">
                                <Button
                                  type="button"
                                  size="sm"
                                  className="w-full"
                                  disabled={!selectedExistingFileId || linkingExistingFile}
                                  onClick={() => void handleLinkExistingFileToPerson()}
                                >
                                  {linkingExistingFile ? "Vinculando..." : "Vincular"}
                                </Button>
                              </div>
                            </div>
                          </div>
                        )}

                        {loadingPersonFiles ? (
                          <div className="py-4 text-center text-xs text-muted-foreground">
                            Carregando documentos vinculados...
                          </div>
                        ) : personFiles.length === 0 ? (
                          <div className="rounded-lg border border-dashed border-border p-5 text-center text-xs text-muted-foreground">
                            Nenhum documento digital vinculado a <strong>{form.name}</strong> ainda. Clique em{" "}
                            <strong>+ Enviar Documento</strong> ou <strong>Vincular Existente</strong>.
                          </div>
                        ) : (
                          <div className="divide-y divide-border/60 rounded-lg border border-border overflow-hidden">
                            {personFiles.map((docFile) => {
                              const linkInfo = (docFile.linked_persons || []).find(
                                (lp) => lp.person_id === form.id
                              );
                              const isPersonalScope = (docFile.scope || "shared") === "personal";
                              const fileCode = getFileCode(docFile);
                              return (
                                <div
                                  key={docFile.id}
                                  className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5 bg-card hover:bg-muted/30 text-xs"
                                >
                                  <div className="flex items-center gap-2.5 min-w-0 flex-1">
                                    <div className="h-8 w-8 rounded-md border border-border bg-muted/40 flex items-center justify-center text-primary shrink-0">
                                      <IconFileText size={16} />
                                    </div>
                                    <div className="min-w-0 flex-1">
                                      <div className="flex flex-wrap items-center gap-1.5">
                                        <span className="font-semibold text-foreground truncate">
                                          {docFile.filename}
                                        </span>
                                        <button
                                          type="button"
                                          onClick={() => {
                                            navigator.clipboard.writeText(fileCode);
                                            setCopiedDocCodeId(docFile.id);
                                            setTimeout(() => setCopiedDocCodeId(null), 2000);
                                          }}
                                          className="inline-flex items-center gap-1 rounded border border-border bg-muted/40 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-primary hover:bg-primary/10"
                                          title="Copiar código do arquivo"
                                        >
                                          {copiedDocCodeId === docFile.id ? "Copiado!" : fileCode}
                                        </button>
                                        {linkInfo?.role_label && (
                                          <span className="rounded border border-primary/30 bg-primary/8 px-1.5 py-0.5 text-[10px] font-medium text-primary">
                                            {linkInfo.role_label}
                                          </span>
                                        )}
                                        {linkInfo?.expires_at && (
                                          <span className="rounded border border-border bg-muted/50 px-1.5 py-0.5 text-[10px] text-muted-foreground">
                                            Validade: {isoToBrDate(linkInfo.expires_at)}
                                          </span>
                                        )}
                                      </div>
                                      <div className="flex items-center gap-2 text-[11px] text-muted-foreground">
                                        <span
                                          className={
                                            isPersonalScope
                                              ? "text-emerald-600 dark:text-emerald-400 font-medium"
                                              : "text-sky-600 dark:text-sky-400 font-medium"
                                          }
                                        >
                                          {isPersonalScope ? "Meus Arquivos (Privado)" : "Compartilhados"}
                                        </span>
                                        <span>·</span>
                                        <span>{formatFileSize(docFile.file_size_bytes)}</span>
                                        {(docFile.linked_persons?.length || 0) > 1 && (
                                          <>
                                            <span>·</span>
                                            <span>
                                              Vinculado a {docFile.linked_persons?.length} pessoas
                                            </span>
                                          </>
                                        )}
                                      </div>
                                    </div>
                                  </div>

                                  <div className="flex items-center gap-1">
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="ghost"
                                      onClick={() => {
                                        setActivePersonDocFile(docFile);
                                        setPersonAttachmentModalOpen(true);
                                      }}
                                      title="Visualizar / Editar metadados do documento"
                                    >
                                      <IconEye size={14} />
                                    </Button>
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="ghost"
                                      onClick={() => {
                                        window.open(withAuthMediaUrl(docFile.download_url), "_blank");
                                      }}
                                      title="Baixar / Abrir arquivo"
                                    >
                                      <IconDownload size={14} />
                                    </Button>
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="ghost"
                                      onClick={() => void handleUnlinkFileFromPerson(docFile.id)}
                                      className="text-destructive hover:text-destructive"
                                      title="Desvincular documento desta pessoa (mantém o arquivo na pasta original)"
                                    >
                                      <IconTrash size={14} />
                                    </Button>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </>
                    )}
                  </div>
                </div>
              )}

              {/* TAB 3: CONTATOS & WHATSAPP */}
              {activeTab === "contact" && (
                <div className="rounded-lg border border-border p-4 space-y-4">
                  <div className="flex items-center justify-between">
                    <div className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                      Canais de Comunicação & Integração WhatsApp
                    </div>
                    {form.whatsapp_contact_name && (
                      <span className="text-xs font-medium text-emerald-600 dark:text-emerald-400">
                        Vinculado ao App Conversa: {form.whatsapp_contact_name}
                      </span>
                    )}
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                    <div className="md:col-span-6">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">E-mail Principal</label>
                      <ClearableInput
                        type="email"
                        value={form.ct_main_email}
                        onChange={(e) => setForm((p) => ({ ...p, ct_main_email: e.target.value }))}
                        onClear={() => setForm((p) => ({ ...p, ct_main_email: "" }))}
                        placeholder="contato@empresa.com.br"
                      />
                    </div>

                    <div className="md:col-span-6">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        Site ou Rede Social
                      </label>
                      <ClearableInput
                        value={form.ct_website_url}
                        onChange={(e) =>
                          setForm((p) => ({ ...p, ct_website_url: e.target.value }))
                        }
                        onClear={() => setForm((p) => ({ ...p, ct_website_url: "" }))}
                        placeholder="https://..."
                      />
                    </div>

                    <div className="md:col-span-4">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">Celular</label>
                      <ClearableInput
                        value={form.ct_mobile_phone}
                        onChange={(e) =>
                          setForm((p) => ({ ...p, ct_mobile_phone: e.target.value }))
                        }
                        onClear={() => setForm((p) => ({ ...p, ct_mobile_phone: "" }))}
                        placeholder="(00) 00000-0000"
                      />
                    </div>

                    <div className="md:col-span-4">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">WhatsApp</label>
                      <ClearableInput
                        value={form.ct_whatsapp_phone}
                        onChange={(e) =>
                          setForm((p) => ({ ...p, ct_whatsapp_phone: e.target.value }))
                        }
                        onClear={() => setForm((p) => ({ ...p, ct_whatsapp_phone: "" }))}
                        placeholder="(00) 00000-0000"
                      />
                    </div>

                    <div className="md:col-span-4">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">Telefone Fixo</label>
                      <ClearableInput
                        value={form.ct_landline_phone}
                        onChange={(e) =>
                          setForm((p) => ({ ...p, ct_landline_phone: e.target.value }))
                        }
                        onClear={() => setForm((p) => ({ ...p, ct_landline_phone: "" }))}
                        placeholder="(00) 0000-0000"
                      />
                    </div>

                    <div className="md:col-span-12">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        Observações / Histórico Geral
                      </label>
                      <textarea
                        rows={3}
                        value={form.notes}
                        onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))}
                        placeholder="Anotações relevantes sobre este cadastro..."
                        className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary/30"
                      />
                    </div>
                  </div>
                </div>
              )}

              {/* TAB 4: ENDEREÇO (BRASILAPI CEP) */}
              {activeTab === "address" && (
                <div className="rounded-lg border border-border p-4 space-y-4">
                  <div className="flex items-center justify-between">
                    <div className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                      Localização & Endereço (Enriquecimento via BrasilAPI CEP)
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => handleEnrichCep()}
                      disabled={enrichingCep}
                    >
                      <IconSearch size={14} className="mr-1.5" />
                      {enrichingCep ? "Buscando CEP..." : "Buscar CEP"}
                    </Button>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                    <div className="md:col-span-3">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">CEP</label>
                      <ClearableInput
                        value={form.addr_postcode}
                        onChange={(e) => setForm((p) => ({ ...p, addr_postcode: e.target.value }))}
                        onClear={() => setForm((p) => ({ ...p, addr_postcode: "" }))}
                        onBlur={() => handleEnrichCep()}
                        placeholder="00000-000"
                      />
                    </div>

                    <div className="md:col-span-6">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">Logradouro</label>
                      <ClearableInput
                        value={form.addr_street}
                        onChange={(e) => setForm((p) => ({ ...p, addr_street: e.target.value }))}
                        onClear={() => setForm((p) => ({ ...p, addr_street: "" }))}
                        placeholder="Rua, Avenida, Alameda..."
                      />
                    </div>

                    <div className="md:col-span-3">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">Número</label>
                      <ClearableInput
                        value={form.addr_number}
                        onChange={(e) => setForm((p) => ({ ...p, addr_number: e.target.value }))}
                        onClear={() => setForm((p) => ({ ...p, addr_number: "" }))}
                        placeholder="Ex: 120, S/N"
                      />
                    </div>

                    <div className="md:col-span-4">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">Complemento</label>
                      <ClearableInput
                        value={form.addr_complement}
                        onChange={(e) =>
                          setForm((p) => ({ ...p, addr_complement: e.target.value }))
                        }
                        onClear={() => setForm((p) => ({ ...p, addr_complement: "" }))}
                        placeholder="Sala, Bloco, Apto..."
                      />
                    </div>

                    <div className="md:col-span-4">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">Bairro</label>
                      <ClearableInput
                        value={form.addr_neighborhood}
                        onChange={(e) =>
                          setForm((p) => ({ ...p, addr_neighborhood: e.target.value }))
                        }
                        onClear={() => setForm((p) => ({ ...p, addr_neighborhood: "" }))}
                        placeholder="Bairro"
                      />
                    </div>

                    <div className="md:col-span-3">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">Cidade</label>
                      <ClearableInput
                        value={form.addr_city}
                        onChange={(e) => setForm((p) => ({ ...p, addr_city: e.target.value }))}
                        onClear={() => setForm((p) => ({ ...p, addr_city: "" }))}
                        placeholder="Município"
                      />
                    </div>

                    <div className="md:col-span-1">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">UF</label>
                      <ClearableInput
                        value={form.addr_state}
                        onChange={(e) =>
                          setForm((p) => ({
                            ...p,
                            addr_state: e.target.value.toUpperCase().slice(0, 2),
                          }))
                        }
                        onClear={() => setForm((p) => ({ ...p, addr_state: "" }))}
                        placeholder="UF"
                      />
                    </div>
                  </div>
                </div>
              )}

              {/* Modal Footer */}
              <div className="flex items-center justify-end gap-2 border-t border-border pt-4">
                <Button type="button" variant="outline" onClick={() => setModalOpen(false)}>
                  Cancelar
                </Button>
                <Button type="submit" disabled={saving}>
                  <IconCheck size={15} className="mr-1.5" />
                  {saving ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* =====================================================================
          MODAL: MOVER / UNIFICAR RECURSOS ENTRE PESSOAS (`person_move`)
         ===================================================================== */}
      {moveModalPerson && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4"
        >
          <div className="w-full max-w-xl rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <div className="flex items-center gap-2">
                <IconArrowsExchange size={18} className="text-primary" />
                <h3 className="text-sm font-bold">Mover / Unificar Recursos de Pessoa</h3>
              </div>
              <button
                type="button"
                onClick={() => setMoveModalPerson(null)}
                className="rounded-md p-1 text-muted-foreground hover:text-foreground"
              >
                <IconX size={16} />
              </button>
            </div>

            <div className="p-5 space-y-4 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-normal block text-muted-foreground mb-1">
                    Pessoa de Origem (Duplicada)
                  </label>
                  <div className="rounded-md border border-border bg-muted/40 px-3 py-2 font-semibold text-foreground">
                    {moveModalPerson.name}
                  </div>
                </div>

                <div>
                  <label className="text-xs font-normal text-muted-foreground block mb-1">
                    Pessoa de Destino <span className="text-destructive">*</span>
                  </label>
                  <SearchableSelect
                    value={moveTargetId}
                    onChange={setMoveTargetId}
                    options={[
                      { value: "", label: "Selecione a pessoa de destino..." },
                      ...persons
                        .filter((p) => p.id !== moveModalPerson.id && !p.is_trashed)
                        .map((p) => ({
                          value: p.id,
                          label: `${p.name} (${formatCpfCnpj(p.doc_num)})`,
                        })),
                    ]}
                    placeholder="Buscar pessoa de destino..."
                  />
                </div>
              </div>

              <div className="rounded-lg border border-border p-3.5 space-y-2">
                <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground">
                  Recursos Disponíveis para Transferência
                </div>
                {(moveDeps?.movable_resources || []).map((item) => {
                  const checked = moveSelectedKeys.includes(item.key);
                  return (
                    <label
                      key={item.key}
                      className="flex items-center justify-between gap-2 rounded border border-border px-3 py-2 cursor-pointer"
                    >
                      <span>{item.label}</span>
                      <Switch
                        checked={checked}
                        onCheckedChange={(val) =>
                          setMoveSelectedKeys((prev) =>
                            val ? [...prev, item.key] : prev.filter((k) => k !== item.key)
                          )
                        }
                      />
                    </label>
                  );
                })}
              </div>

              <label className="flex items-center justify-between rounded-lg border border-border bg-muted/20 px-3 py-2.5 cursor-pointer">
                <span>Mover cadastro de origem para a Lixeira após concluir a unificação</span>
                <Switch checked={moveTrashSource} onCheckedChange={setMoveTrashSource} />
              </label>

              <div className="flex justify-end gap-2 pt-2 border-t border-border">
                <Button variant="outline" size="sm" onClick={() => setMoveModalPerson(null)}>
                  Cancelar
                </Button>
                <Button
                  size="sm"
                  disabled={!moveTargetId || movingSubmitting}
                  onClick={handleConfirmMove}
                >
                  <IconArrowsExchange size={14} className="mr-1.5" />
                  {movingSubmitting ? "Transferindo..." : "Confirmar Transferência"}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* =====================================================================
          MODAL: LINK DE AUTO-CADASTRO EXTERNO TEMPORÁRIO (24H)
         ===================================================================== */}
      {inviteModalOpen && inviteResult && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 m-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4"
        >
          <div className="w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden">
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5 bg-muted/20">
              <div className="flex items-center gap-2">
                <IconLink size={17} className="text-primary" />
                <h3 className="text-sm font-bold">Link Temporário de Auto-Cadastro (24h)</h3>
              </div>
              <button
                type="button"
                onClick={() => setInviteModalOpen(false)}
                className="rounded-md p-1 text-muted-foreground hover:text-foreground"
              >
                <IconX size={16} />
              </button>
            </div>

            <div className="p-5 space-y-4 text-xs">
              <p className="text-muted-foreground leading-relaxed">
                Compartilhe este link temporário (válido por 24 horas) para preenchimento externo
                de cadastro de pessoa:
              </p>

              <div className="flex items-center gap-2">
                <ClearableInput
                  readOnly
                  value={`${window.location.origin}${inviteResult.registration_path}`}
                />
                <Button
                  type="button"
                  size="sm"
                  onClick={() => {
                    navigator.clipboard.writeText(
                      `${window.location.origin}${inviteResult.registration_path}`
                    );
                    setInviteCopied(true);
                  }}
                >
                  <IconCopy size={14} className="mr-1" />
                  {inviteCopied ? "Copiado!" : "Copiar"}
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* =====================================================================
          MODAL DE PROVISIONAMENTO & GESTÃO DE USUÁRIO / RBAC A PARTIR DE PESSOA
         ===================================================================== */}
      {userAccessPerson && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-xl overflow-hidden rounded-xl border border-border bg-card shadow-xl">
            <div className="flex items-center justify-between border-b border-border px-5 py-3.5">
              <div className="flex items-center gap-2.5">
                <IconShieldCheck size={18} className="text-primary" />
                <div>
                  <h3 className="text-sm font-semibold text-foreground">
                    {userAccessPerson.user_id
                      ? "Gerenciar Usuário de Acesso & RBAC"
                      : "Criar Usuário de Acesso a partir de Pessoa"}
                  </h3>
                  <p className="text-[11px] text-muted-foreground">
                    #{userAccessPerson.code} — {userAccessPerson.name}
                  </p>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setUserAccessPerson(null)}
                className="rounded-md p-1 text-muted-foreground hover:text-foreground"
              >
                <IconX size={16} />
              </button>
            </div>

            {!userAccessPerson.user_id ? (
              <form onSubmit={handleProvisionUserFromPerson} className="p-5 space-y-4 text-xs">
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
                      <label className="font-medium text-foreground text-xs">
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
                          onClick={() =>
                            void handleCopyAccessSecret(userAccessPassword, "prov_pwd")
                          }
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
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      const pid = userAccessPerson.id;
                      setUserAccessPerson(null);
                      navigate(`/pes/usuarios/membros?personId=${pid}`);
                    }}
                  >
                    Abrir em Pessoas › Usuários
                  </Button>

                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => setUserAccessPerson(null)}
                    >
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
              <div className="p-5 space-y-4 text-xs">
                <div className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-1.5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-foreground">
                      {userAccessPerson.user_email || userAccessPerson.ct_main_email || "Conta vinculada"}
                    </span>
                    <span
                      className={`font-medium ${
                        userAccessPerson.access_suspended
                          ? "text-destructive"
                          : "text-emerald-600 dark:text-emerald-400"
                      }`}
                    >
                      {userAccessPerson.access_suspended
                        ? "Acesso Suspenso (Pessoa inativa/bloqueada)"
                        : `Ativo · ${userAccessPerson.workspace_role_label || userAccessPerson.workspace_role || "Membro"}`}
                    </span>
                  </div>
                </div>

                {/* 1. Alterar Papel RBAC / Reativar Acesso */}
                <div className="rounded-lg border border-border p-3.5 space-y-2.5">
                  <div className="font-semibold text-foreground">
                    Papel & Permissões no Workspace
                  </div>
                  {userAccessPerson.workspace_role === "owner" ? (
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

                {/* 2. Redefinir Senha */}
                {!(
                  userAccessPerson.workspace_role === "owner" &&
                  activeWorkspace?.role !== "owner"
                ) && (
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

                {/* 3. Revogar Acesso (Preservando o Cadastro de Pessoa) */}
                {userAccessPerson.workspace_role !== "owner" && (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-destructive/30 bg-destructive/5 p-3">
                    <div className="text-[11px] text-muted-foreground max-w-xs">
                      Revoga o acesso ao Workspace mantendo o cadastro da Pessoa (#
                      {userAccessPerson.code}) intacto no diretório.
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
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      const pid = userAccessPerson.id;
                      setUserAccessPerson(null);
                      navigate(`/pes/usuarios/membros?personId=${pid}`);
                    }}
                  >
                    Abrir em Pessoas › Usuários
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => setUserAccessPerson(null)}
                  >
                    Fechar
                  </Button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {activeWorkspace && (
        <AttachmentModal
          open={personAttachmentModalOpen}
          onClose={() => {
            setPersonAttachmentModalOpen(false);
            setActivePersonDocFile(null);
          }}
          workspaceId={activeWorkspace.id}
          initialFile={activePersonDocFile}
          defaultEntityType="pessoas"
          defaultEntityId={form.id || ""}
          defaultCategory="documento"
          defaultScope={uploadDocScope}
          defaultPersonLinks={
            form.id ? [{ person_id: form.id, role_label: "Titular" }] : []
          }
          onSaved={() => {
            if (form.id) void fetchPersonLinkedFiles(form.id);
            void fetchBootstrap();
          }}
          onDeleted={() => {
            if (form.id) void fetchPersonLinkedFiles(form.id);
            void fetchBootstrap();
          }}
        />
      )}
    </div>
  );
};
