import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import {
  IconBuilding,
  IconCheck,
  IconCopy,
  IconCurrencyDollar,
  IconDownload,
  IconEye,
  IconFileText,
  IconIdBadge2,
  IconLink,
  IconMapPin,
  IconPaperclip,
  IconPhone,
  IconQrcode,
  IconReceipt,
  IconSearch,
  IconShieldCheck,
  IconSparkles,
  IconTrash,
  IconUpload,
  IconUser,
  IconUserPlus,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { MaskedInput } from "@/components/ui/masked-input";
import { Modal } from "@/components/ui/modal";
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
import {
  DEFAULT_EDUCATION_LEVELS,
  DEFAULT_MARITAL_STATUSES,
  PERSON_ROLE_DEFINITIONS,
  type PessoasGroup,
  type PessoasInviteRead,
  type PersonCredentialsSource,
  type PessoasPerson,
  brToIsoDate,
  copyTextToClipboard,
  formatCpfCnpj,
  formatPersonCredentialsCopyText,
  formatPhoneBr,
  isoToBrDate,
  normalizePersonNameUppercase,
  onlyDigits,
} from "../pessoasApi";
import {
  PersonUserAccessModal,
  type PersonUserAccessFeedback,
} from "./PersonUserAccessModal";
import { PersonAccessDataDialog } from "./PersonAccessDataDialog";
import { PersonFinancialAccountsSection } from "./PersonFinancialAccountsSection";
import { PersonFinancialStatementSection } from "./PersonFinancialStatementSection";

export type PersonModalTab = "main" | "documents" | "contact" | "address" | "financial";

export interface PersonFormState {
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

/** No celular, o financeiro e o acesso de usuários ficam só no computador. */
const MOBILE_TABS: Array<{ id: PersonModalTab; label: string }> = [
  { id: "main", label: "Principal" },
  { id: "documents", label: "Documentos" },
  { id: "contact", label: "Contato" },
  { id: "address", label: "Endereço" },
];

/** Alvos de toque maiores e campos de 16px, para o iPhone não ampliar a tela ao digitar. */
const MOBILE_FORM_CLASSES =
  "pb-6 [&_input]:text-base [&_input:not([type=checkbox])]:min-h-11 [&_textarea]:text-base [&_button[role=combobox]]:min-h-11";

export interface PersonFormModalProps {
  open: boolean;
  /** Versão simplificada para o celular, sem financeiro nem usuários. */
  mobile?: boolean;
  workspaceId?: string;
  currentUserRole?: string;
  person?: PessoasPerson | null;
  personId?: string | null;
  presetRole?: "customer" | "supplier" | "employee" | "contact";
  initialTab?: PersonModalTab;
  initialEmail?: string;
  initialName?: string;
  groups?: PessoasGroup[];
  educationLevels?: string[];
  maritalStatuses?: string[];
  onClose: () => void;
  onSaved?: (savedPerson: PessoasPerson) => void | Promise<void>;
  onUserAccessChanged?: () => void | Promise<void>;
  onFeedback?: (feedback: { type: "success" | "error"; text: string }) => void;
}

function todayBr(): string {
  const now = new Date();
  const dd = String(now.getDate()).padStart(2, "0");
  const mm = String(now.getMonth() + 1).padStart(2, "0");
  const yyyy = now.getFullYear();
  return `${dd}/${mm}/${yyyy}`;
}

export function makeEmptyPersonForm(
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

export function personToForm(p: PessoasPerson): PersonFormState {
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

/**
 * Modal universal de Cadastro / Edição de Pessoa em Tela Cheia fixa (100vw × 100vh),
 * reutilizado em todos os diretórios `/pes/*`, na Ficha de `/crm/inbox` e nos demais vínculos.
 */
export const PersonFormModal: React.FC<PersonFormModalProps> = ({
  open,
  mobile = false,
  workspaceId,
  currentUserRole,
  person,
  personId,
  presetRole,
  initialTab = "main",
  initialEmail,
  initialName,
  groups,
  educationLevels,
  maritalStatuses,
  onClose,
  onSaved,
  onUserAccessChanged,
  onFeedback,
}) => {
  const { navigate } = useRouter();
  const [activeTab, setActiveTab] = useState<PersonModalTab>(initialTab);
  const [financialSubTab, setFinancialSubTab] = useState<"statement" | "accounts">("statement");
  const [financialSubModalOpen, setFinancialSubModalOpen] = useState(false);
  const [form, setForm] = useState<PersonFormState>(() =>
    person ? personToForm(person) : makeEmptyPersonForm(presetRole)
  );
  const [loadedPerson, setLoadedPerson] = useState<PessoasPerson | null>(person ?? null);
  const [loadingPerson, setLoadingPerson] = useState(false);
  const [saving, setSaving] = useState(false);
  const [enrichingCnpj, setEnrichingCnpj] = useState(false);
  const [enrichingCep, setEnrichingCep] = useState(false);
  const [localFeedback, setLocalFeedback] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const [fetchedGroups, setFetchedGroups] = useState<PessoasGroup[]>([]);
  const effectiveGroups = groups ?? fetchedGroups;
  const effectiveEducationLevels =
    educationLevels && educationLevels.length > 0
      ? educationLevels
      : DEFAULT_EDUCATION_LEVELS;
  const effectiveMaritalStatuses =
    maritalStatuses && maritalStatuses.length > 0
      ? maritalStatuses
      : DEFAULT_MARITAL_STATUSES;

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

  // Link de Auto-Cadastro 24h (Modo Criação)
  const [inviteModalOpen, setInviteModalOpen] = useState(false);
  const [inviteResult, setInviteResult] = useState<PessoasInviteRead | null>(null);
  const [inviteCopied, setInviteCopied] = useState(false);
  const [copiedCredentials, setCopiedCredentials] = useState(false);
  const [accessData, setAccessData] = useState<PersonCredentialsSource | null>(null);

  // Modal secundário de Credenciais / RBAC
  const [userAccessPerson, setUserAccessPerson] = useState<PessoasPerson | null>(null);

  const loadSeqRef = useRef(0);

  const effectivePersonId = person?.id ?? personId ?? null;
  const isEditMode = Boolean(form.id || effectivePersonId);

  const fetchPersonLinkedFiles = useCallback(
    async (targetPersonId: string) => {
      if (!workspaceId || !targetPersonId) return;
      setLoadingPersonFiles(true);
      try {
        const res = await AXIOS_INSTANCE.get<StoredFileItem[]>(
          `/api/v1/workspaces/${workspaceId}/storage/persons/${targetPersonId}/files`
        );
        setPersonFiles(Array.isArray(res.data) ? res.data : []);
      } catch {
        setPersonFiles([]);
      } finally {
        setLoadingPersonFiles(false);
      }
    },
    [workspaceId]
  );

  const fetchAvailableStorageFiles = useCallback(async () => {
    if (!workspaceId) return;
    try {
      const res = await AXIOS_INSTANCE.get<{ items?: StoredFileItem[] }>(
        `/api/v1/workspaces/${workspaceId}/storage/files?limit=200`
      );
      setAvailableStorageFiles(Array.isArray(res.data?.items) ? res.data.items : []);
    } catch {
      setAvailableStorageFiles([]);
    }
  }, [workspaceId]);

  const reloadPersonRecord = useCallback(
    async (targetPersonId: string) => {
      if (!workspaceId || !targetPersonId) return null;
      const res = await AXIOS_INSTANCE.get<PessoasPerson>(
        `/api/v1/workspaces/${workspaceId}/pessoas/items/${targetPersonId}`
      );
      return res.data;
    },
    [workspaceId]
  );

  useEffect(() => {
    if (!open) {
      setUserAccessPerson(null);
      setPersonAttachmentModalOpen(false);
      setActivePersonDocFile(null);
      setInviteModalOpen(false);
      setCopiedCredentials(false);
      return;
    }

    const seq = ++loadSeqRef.current;
    setActiveTab(initialTab);
    setFinancialSubTab("statement");
    setFinancialSubModalOpen(false);
    setLocalFeedback(null);
    setLinkExistingOpen(false);

    if (person) {
      setLoadedPerson(person);
      setForm(personToForm(person));
      setLoadingPerson(false);
    } else if (personId && workspaceId) {
      setLoadedPerson(null);
      setForm(makeEmptyPersonForm(presetRole));
      setLoadingPerson(true);
      void reloadPersonRecord(personId)
        .then((fetched) => {
          if (loadSeqRef.current !== seq) return;
          if (fetched) {
            setLoadedPerson(fetched);
            setForm(personToForm(fetched));
          }
        })
        .catch((err: unknown) => {
          if (loadSeqRef.current !== seq) return;
          const apiErr = err as { response?: { data?: { detail?: string; message?: string } } };
          setLocalFeedback({
            type: "error",
            text:
              apiErr?.response?.data?.detail ||
              apiErr?.response?.data?.message ||
              "Não foi possível carregar os dados da Pessoa selecionada.",
          });
        })
        .finally(() => {
          if (loadSeqRef.current === seq) {
            setLoadingPerson(false);
          }
        });
    } else {
      setLoadedPerson(null);
      const baseForm = makeEmptyPersonForm(presetRole);
      if (initialName?.trim()) {
        baseForm.name = normalizePersonNameUppercase(initialName);
      }
      if (initialEmail?.trim()) {
        baseForm.ct_main_email = initialEmail.trim().toLowerCase();
      }
      setForm(baseForm);
      setLoadingPerson(false);
    }
  }, [open, person, personId, workspaceId, presetRole, initialTab, initialEmail, initialName, reloadPersonRecord]);

  useEffect(() => {
    if (!open || !workspaceId || groups !== undefined) return;
    let cancelled = false;
    AXIOS_INSTANCE.get<PessoasGroup[]>(`/api/v1/workspaces/${workspaceId}/pessoas/groups`)
      .then((res) => {
        if (!cancelled && Array.isArray(res.data)) {
          setFetchedGroups(res.data);
        }
      })
      .catch(() => {
        if (!cancelled) setFetchedGroups([]);
      });
    return () => {
      cancelled = true;
    };
  }, [open, workspaceId, groups]);

  useEffect(() => {
    if (open && form.id) {
      void fetchPersonLinkedFiles(form.id);
    } else {
      setPersonFiles([]);
      setLinkExistingOpen(false);
    }
  }, [open, form.id, fetchPersonLinkedFiles]);

  const handleLinkExistingFileToPerson = async () => {
    if (!workspaceId || !form.id || !selectedExistingFileId) return;
    setLinkingExistingFile(true);
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/storage/files/${selectedExistingFileId}/persons`,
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
      await onUserAccessChanged?.();
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { detail?: string } } };
      setLocalFeedback({
        type: "error",
        text: apiErr?.response?.data?.detail || "Não foi possível vincular o arquivo selecionado.",
      });
    } finally {
      setLinkingExistingFile(false);
    }
  };

  const handleUnlinkFileFromPerson = async (fileId: string) => {
    if (!workspaceId || !form.id) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/storage/files/${fileId}/persons/${form.id}`
      );
      await fetchPersonLinkedFiles(form.id);
      await onUserAccessChanged?.();
    } catch {
      setLocalFeedback({ type: "error", text: "Erro ao desvincular documento da pessoa." });
    }
  };

  const handleGenerateInviteLink = useCallback(async () => {
    if (!workspaceId) return;
    try {
      const res = await AXIOS_INSTANCE.post<PessoasInviteRead>(
        `/api/v1/workspaces/${workspaceId}/pessoas/invites`,
        {
          default_role: presetRole || "customer",
        }
      );
      setInviteResult(res.data);
      setInviteCopied(false);
      setInviteModalOpen(true);
    } catch {
      setLocalFeedback({
        type: "error",
        text: "Erro ao gerar link temporário de auto-cadastro.",
      });
    }
  }, [workspaceId, presetRole]);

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
      setLocalFeedback({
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
        name: normalizePersonNameUppercase(d.razao_social) || prev.name,
        profile_name: normalizePersonNameUppercase(d.nome_fantasia || d.razao_social) || prev.profile_name,
        pj_foundation_date_br: d.data_inicio_atividade
          ? isoToBrDate(d.data_inicio_atividade)
          : prev.pj_foundation_date_br,
        pj_cnae: normalizePersonNameUppercase(d.cnae_fiscal_descricao) || prev.pj_cnae,
        ct_main_email: d.email ? String(d.email).trim().toLowerCase() : prev.ct_main_email,
        ct_mobile_phone: d.ddd_telefone_1 ? formatPhoneBr(d.ddd_telefone_1) : prev.ct_mobile_phone,
        ct_whatsapp_phone: d.ddd_telefone_1
          ? formatPhoneBr(d.ddd_telefone_1)
          : prev.ct_whatsapp_phone,
        addr_postcode: d.cep || prev.addr_postcode,
        addr_street: normalizePersonNameUppercase(d.logradouro) || prev.addr_street,
        addr_number: normalizePersonNameUppercase(d.numero) || prev.addr_number,
        addr_complement: normalizePersonNameUppercase(d.complemento) || prev.addr_complement,
        addr_neighborhood: normalizePersonNameUppercase(d.bairro) || prev.addr_neighborhood,
        addr_city: normalizePersonNameUppercase(d.municipio) || prev.addr_city,
        addr_state: normalizePersonNameUppercase(d.uf) || prev.addr_state,
      }));
      setLocalFeedback({
        type: "success",
        text: `Dados empresariais de ${d.razao_social || digits} preenchidos via BrasilAPI!`,
      });
    } catch {
      setLocalFeedback({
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
        addr_street: normalizePersonNameUppercase(d.street) || prev.addr_street,
        addr_neighborhood: normalizePersonNameUppercase(d.neighborhood) || prev.addr_neighborhood,
        addr_city: normalizePersonNameUppercase(d.city) || prev.addr_city,
        addr_state: normalizePersonNameUppercase(d.state) || prev.addr_state,
      }));
    } catch {
      // Silencioso no blur se CEP não encontrado
    } finally {
      setEnrichingCep(false);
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

  const handleSavePerson = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || loadingPerson) return;
    if (!form.name.trim()) {
      setLocalFeedback({ type: "error", text: "Informe o Nome Completo ou Razão Social." });
      return;
    }

    setSaving(true);
    setLocalFeedback(null);

    const normalizedName = normalizePersonNameUppercase(form.name);
    const normalizedProfileName = form.profile_name.trim()
      ? normalizePersonNameUppercase(form.profile_name)
      : null;
    const normalizedMotherName = form.mother_name.trim()
      ? normalizePersonNameUppercase(form.mother_name)
      : null;
    const normalizedFatherName = form.father_name.trim()
      ? normalizePersonNameUppercase(form.father_name)
      : null;

    const payload = {
      name: normalizedName,
      profile_name: normalizedProfileName,
      doc_num: onlyDigits(form.doc_num) || null,
      person_type: form.person_type,
      status: form.status,
      register_date: brToIsoDate(form.register_date_br) || undefined,
      pf_rg: normalizePersonNameUppercase(form.pf_rg) || null,
      pf_birth_date: brToIsoDate(form.pf_birth_date_br),
      pf_gender: form.pf_gender || null,
      mother_name: normalizedMotherName,
      father_name: normalizedFatherName,
      place_of_birth: normalizePersonNameUppercase(form.place_of_birth) || null,
      education_level: form.education_level || null,
      marital_status: form.marital_status || null,
      pj_state_number: normalizePersonNameUppercase(form.pj_state_number) || null,
      pj_city_number: normalizePersonNameUppercase(form.pj_city_number) || null,
      pj_foundation_date: brToIsoDate(form.pj_foundation_date_br),
      pj_cnae: normalizePersonNameUppercase(form.pj_cnae) || null,
      ct_main_email: form.ct_main_email.trim().toLowerCase() || null,
      ct_website_url: form.ct_website_url.trim() || null,
      ct_mobile_phone: form.ct_mobile_phone.trim() || null,
      ct_whatsapp_phone: (form.ct_whatsapp_phone || form.ct_mobile_phone).trim() || null,
      ct_landline_phone: form.ct_landline_phone.trim() || null,
      addr_postcode: form.addr_postcode.trim() || null,
      addr_street: normalizePersonNameUppercase(form.addr_street) || null,
      addr_number: normalizePersonNameUppercase(form.addr_number) || null,
      addr_complement: normalizePersonNameUppercase(form.addr_complement) || null,
      addr_neighborhood: normalizePersonNameUppercase(form.addr_neighborhood) || null,
      addr_city: normalizePersonNameUppercase(form.addr_city) || null,
      addr_state: normalizePersonNameUppercase(form.addr_state) || null,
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
      const targetId = form.id || personId;
      let saved: PessoasPerson;
      let fb: { type: "success" | "error"; text: string };

      if (targetId) {
        const res = await AXIOS_INSTANCE.put<PessoasPerson>(
          `/api/v1/workspaces/${workspaceId}/pessoas/items/${targetId}`,
          payload
        );
        saved = res.data;
        fb = {
          type: "success",
          text: `Cadastro de "${normalizedName}" atualizado e sincronizado com Finanças e Conversa!`,
        };
      } else {
        const res = await AXIOS_INSTANCE.post<PessoasPerson>(
          `/api/v1/workspaces/${workspaceId}/pessoas/items`,
          payload
        );
        saved = res.data;
        fb = {
          type: "success",
          text: `Cadastro de "${normalizedName}" criado com sucesso!`,
        };
      }

      onFeedback?.(fb);
      onClose();
      await onSaved?.(saved);
    } catch (err: unknown) {
      const apiErr = err as { response?: { data?: { detail?: string; message?: string } } };
      const msg =
        apiErr?.response?.data?.detail ||
        apiErr?.response?.data?.message ||
        "Erro ao salvar cadastro da pessoa.";
      setLocalFeedback({ type: "error", text: msg });
      onFeedback?.({ type: "error", text: msg });
    } finally {
      setSaving(false);
    }
  };

  const canCopyCredentials = isEditMode && (presetRole === "employee" || presetRole === "contact");

  const handleCopyFormCredentials = async () => {
    const source: PersonCredentialsSource = {
      name: form.name || loadedPerson?.name || "",
      ct_whatsapp_phone: form.ct_whatsapp_phone || loadedPerson?.ct_whatsapp_phone || null,
      ct_mobile_phone: form.ct_mobile_phone || loadedPerson?.ct_mobile_phone || null,
      ct_landline_phone: form.ct_landline_phone || loadedPerson?.ct_landline_phone || null,
      doc_num: form.doc_num || loadedPerson?.doc_num || null,
      pf_rg: form.pf_rg || loadedPerson?.pf_rg || null,
      mother_name: form.mother_name || loadedPerson?.mother_name || null,
    };
    if (presetRole === "employee") {
      setAccessData(source);
      return;
    }
    const text = formatPersonCredentialsCopyText(source, "contact");
    const ok = await copyTextToClipboard(text);
    if (ok) {
      setCopiedCredentials(true);
      setLocalFeedback({
        type: "success",
        text: "Dados copiados para a área de transferência.",
      });
      window.setTimeout(() => setCopiedCredentials(false), 2000);
    } else {
      setLocalFeedback({
        type: "error",
        text: "Não foi possível copiar os dados para a área de transferência.",
      });
    }
  };

  const modalTitle = useMemo(() => {
    if (mobile) return isEditMode ? "Editar cadastro" : "Novo cadastro";
    if (!isEditMode) return "Novo Cadastro de Pessoa (PF / PJ)";
    const displayName = form.name || loadedPerson?.name;
    return displayName ? `Editar Pessoa — ${displayName}` : "Editar Pessoa";
  }, [mobile, isEditMode, form.name, loadedPerson?.name]);

  return (
    <>
      <Modal
        open={open}
        onClose={onClose}
        size="full"
        allowFullscreenToggle={false}
        closeOnEsc={
          !userAccessPerson &&
          !accessData &&
          !personAttachmentModalOpen &&
          !inviteModalOpen &&
          !financialSubModalOpen
        }
        icon={<IconUser size={18} />}
        title={modalTitle}
        subtitle={
          mobile
            ? undefined
            : "Cadastro Único Mestre sincronizado automaticamente com Finanças e Conversa."
        }
        headerActions={
          !isEditMode && !mobile ? (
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
          ) : undefined
        }
        subHeader={
          mobile ? (
            <div className="-mx-3 -my-2.5 grid grid-cols-4">
              {MOBILE_TABS.map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setActiveTab(tab.id)}
                  aria-pressed={activeTab === tab.id}
                  className={`min-h-12 border-b-2 text-xs font-semibold transition-colors ${
                    activeTab === tab.id
                      ? "border-primary text-primary"
                      : "border-transparent text-muted-foreground"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-1 -mb-2.5">
              <button
                type="button"
                onClick={() => setActiveTab("main")}
                className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2 text-xs font-semibold transition-colors ${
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
                className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2 text-xs font-semibold transition-colors ${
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
                className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2 text-xs font-semibold transition-colors ${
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
                className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2 text-xs font-semibold transition-colors ${
                  activeTab === "address"
                    ? "border-primary text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                <IconMapPin size={15} />
                4. Endereço (BrasilAPI)
              </button>

              <button
                type="button"
                onClick={() => setActiveTab("financial")}
                className={`inline-flex items-center gap-1.5 border-b-2 px-4 py-2 text-xs font-semibold transition-colors ${
                  activeTab === "financial"
                    ? "border-primary text-primary"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                }`}
              >
                <IconCurrencyDollar size={15} />
                5. Financeiro
              </button>
            </div>
          )
        }
        bodyClassName={mobile ? "p-3 bg-muted/10" : "p-5 sm:p-6 bg-muted/10"}
        footer={
          mobile ? (
            <div className="pb-safe grid w-full grid-cols-2 gap-2.5">
              <Button type="button" variant="outline" onClick={onClose} className="h-12 text-base">
                Cancelar
              </Button>
              <Button
                type="submit"
                form="person-master-form"
                disabled={saving || loadingPerson}
                className="h-12 text-base"
              >
                {saving ? "Salvando..." : "Salvar"}
              </Button>
            </div>
          ) : (
            <div className="flex w-full items-center justify-between gap-3">
              <div className="text-xs text-muted-foreground">
                {loadedPerson?.code ? (
                  <span>
                    Registro{" "}
                    <strong className="font-mono font-semibold text-foreground">
                      #{loadedPerson.code}
                    </strong>
                  </span>
                ) : (
                  <span>Preencha os dados cadastrais e papéis da Pessoa.</span>
                )}
              </div>
              <div className="flex items-center gap-2">
                {canCopyCredentials && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void handleCopyFormCredentials()}
                    disabled={loadingPerson}
                  >
                    {copiedCredentials ? (
                      <IconCheck size={14} className="mr-1.5 text-emerald-500" />
                    ) : (
                      <IconCopy size={14} className="mr-1.5" />
                    )}
                    {copiedCredentials ? "Copiado!" : "Copiar Dados"}
                  </Button>
                )}
                <Button type="button" variant="outline" size="sm" onClick={onClose}>
                  Cancelar
                </Button>
                <Button
                  type="submit"
                  form="person-master-form"
                  size="sm"
                  disabled={saving || loadingPerson}
                >
                  <IconCheck size={15} className="mr-1.5" />
                  {saving ? "Salvando..." : "Salvar"}
                </Button>
              </div>
            </div>
          )
        }
      >
        <form
          id="person-master-form"
          onSubmit={handleSavePerson}
          className={`max-w-6xl mx-auto space-y-5 ${mobile ? MOBILE_FORM_CLASSES : ""}`}
        >
          {localFeedback && (
            <div
              className={`flex items-center justify-between gap-3 rounded-lg border px-4 py-2.5 text-xs ${
                localFeedback.type === "success"
                  ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                  : "border-destructive/40 bg-destructive/10 text-destructive"
              }`}
            >
              <span>{localFeedback.text}</span>
              <button
                type="button"
                onClick={() => setLocalFeedback(null)}
                className="opacity-70 hover:opacity-100"
              >
                <IconX size={14} />
              </button>
            </div>
          )}

          {loadingPerson ? (
            <div className="rounded-lg border border-border bg-card p-10 text-center text-xs text-muted-foreground">
              Carregando cadastro completo da Pessoa...
            </div>
          ) : (
            <>
              {/* TAB 1: PRINCIPAL */}
              {activeTab === "main" && (
                <div className="space-y-5">
                  <div className="rounded-lg border border-border bg-card p-4 space-y-4">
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
                                void handleEnrichCnpj(d);
                              }
                            }}
                            placeholder="000.000.000-00 ou CNPJ"
                          />
                          {onlyDigits(form.doc_num).length === 14 && (
                            <Button
                              type="button"
                              size="sm"
                              variant="outline"
                              onClick={() => void handleEnrichCnpj()}
                              disabled={enrichingCnpj}
                              title="Consultar dados empresariais na BrasilAPI"
                            >
                              <IconSparkles size={14} />
                            </Button>
                          )}
                        </div>
                      </div>

                      <div className="md:col-span-3">
                        <label className="block font-normal text-muted-foreground text-xs mb-1">
                          Natureza
                        </label>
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
                        <label className="block font-normal text-muted-foreground text-xs mb-1">
                          Status
                        </label>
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
                        <label className="block font-normal text-muted-foreground text-xs mb-1">
                          Data Cadastro
                        </label>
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
                          uppercase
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
                          uppercase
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

                  {/* 10 Papéis Identificados no Sistema */}
                  <div className="rounded-lg border border-border bg-card p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        Papéis Atribuídos no Sistema (Sincronização Automática)
                      </span>
                      <span className="text-[11px] text-muted-foreground">
                        Cliente/Fornecedor sincronizam automaticamente com o App Finanças
                      </span>
                    </div>

                    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5">
                      {PERSON_ROLE_DEFINITIONS.filter(
                        (roleDef) => !mobile || roleDef.key !== "is_user"
                      ).map((roleDef) => {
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

                    {loadedPerson && !mobile && (
                      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-muted/20 px-3.5 py-2.5 text-xs">
                        <div className="flex items-center gap-2.5">
                          <IconShieldCheck
                            size={16}
                            className={
                              loadedPerson.user_id
                                ? loadedPerson.access_suspended
                                  ? "text-destructive"
                                  : "text-emerald-600 dark:text-emerald-400"
                                : "text-muted-foreground"
                            }
                          />
                          <div>
                            <div className="font-semibold text-foreground">
                              {loadedPerson.user_id
                                ? `Usuário Vinculado: ${loadedPerson.user_email || loadedPerson.ct_main_email || "Conta ativa"}`
                                : "Sem credencial de acesso ao Workspace"}
                            </div>
                            <div className="text-[11px] text-muted-foreground">
                              {loadedPerson.user_id
                                ? `Papel RBAC: ${loadedPerson.workspace_role_label || loadedPerson.workspace_role || "Membro"}${
                                    loadedPerson.access_suspended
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
                          onClick={() => setUserAccessPerson(loadedPerson)}
                        >
                          {loadedPerson.user_id ? (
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
                  <div className="rounded-lg border border-border bg-card p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        Grupos de Pessoas Vinculados
                      </span>
                      <span className="text-[11px] text-muted-foreground">
                        Gerencie grupos no Menu Drawer (Cadastros Auxiliares)
                      </span>
                    </div>

                    {effectiveGroups.length === 0 ? (
                      <div className="text-xs text-muted-foreground">
                        Nenhum grupo cadastrado ainda.
                      </div>
                    ) : (
                      <div className="flex flex-wrap gap-2">
                        {effectiveGroups.map((grp) => {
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
                    <div className="rounded-lg border border-border bg-card p-4 space-y-4">
                      <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        <IconIdBadge2 size={15} className="text-primary" />
                        <span>Documentos e Dados de Pessoa Física (PF)</span>
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                        <div className="md:col-span-3">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            RG
                          </label>
                          <ClearableInput
                            uppercase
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
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            Gênero
                          </label>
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
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            Naturalidade
                          </label>
                          <ClearableInput
                            uppercase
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
                              ...effectiveEducationLevels.map((lvl) => ({ value: lvl, label: lvl })),
                            ]}
                          />
                        </div>

                        <div className="md:col-span-6">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            Estado Civil
                          </label>
                          <SearchableSelect
                            value={form.marital_status}
                            onChange={(val) => setForm((p) => ({ ...p, marital_status: val }))}
                            options={[
                              { value: "", label: "Escolha..." },
                              ...effectiveMaritalStatuses.map((ms) => ({ value: ms, label: ms })),
                            ]}
                          />
                        </div>

                        <div className="md:col-span-6">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            Nome da Mãe
                          </label>
                          <ClearableInput
                            uppercase
                            value={form.mother_name}
                            onChange={(e) =>
                              setForm((p) => ({ ...p, mother_name: e.target.value }))
                            }
                            onClear={() => setForm((p) => ({ ...p, mother_name: "" }))}
                            placeholder="Nome completo da mãe"
                          />
                        </div>

                        <div className="md:col-span-6">
                          <label className="block font-normal text-muted-foreground text-xs mb-1">
                            Nome do Pai
                          </label>
                          <ClearableInput
                            uppercase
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
                    <div className="rounded-lg border border-border bg-card p-4 space-y-4">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-muted-foreground">
                          <IconBuilding size={15} className="text-primary" />
                          <span>Informações Societárias e Fiscais (Pessoa Jurídica — PJ)</span>
                        </div>
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          onClick={() => void handleEnrichCnpj()}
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
                            uppercase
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
                            uppercase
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
                            uppercase
                            value={form.pj_cnae}
                            onChange={(e) => setForm((p) => ({ ...p, pj_cnae: e.target.value }))}
                            onClear={() => setForm((p) => ({ ...p, pj_cnae: "" }))}
                            placeholder="Descrição do CNAE principal"
                          />
                        </div>
                      </div>
                    </div>
                  )}

                  {/* SEÇÃO DE DOCUMENTOS E ARQUIVOS DIGITAIS VINCULADOS */}
                  <div className="rounded-lg border border-border bg-card p-4 space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-muted-foreground">
                          <IconPaperclip size={15} className="text-primary" />
                          <span>
                            Documentos e Arquivos Digitais Vinculados ({personFiles.length})
                          </span>
                        </div>
                        <p className="text-[11px] text-muted-foreground mt-0.5">
                          Arquivos em <strong>Meus Arquivos</strong> continuam privados ao seu
                          usuário; arquivos em <strong>Compartilhados</strong> ficam visíveis para a
                          equipe autorizada.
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
                        Salve o cadastro desta pessoa primeiro para enviar ou vincular documentos
                        digitais de <strong>Meus Arquivos</strong> ou{" "}
                        <strong>Compartilhados</strong>.
                      </div>
                    ) : (
                      <>
                        {linkExistingOpen && (
                          <div className="rounded-lg border border-primary/30 bg-primary/5 p-3 space-y-2.5">
                            <div className="text-xs font-semibold text-foreground">
                              Vincular arquivo existente de Meus Arquivos / Compartilhados a{" "}
                              {form.name}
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
                            Nenhum documento digital vinculado a <strong>{form.name}</strong> ainda.
                            Clique em <strong>+ Enviar Documento</strong> ou{" "}
                            <strong>Vincular Existente</strong>.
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
                                            void navigator.clipboard.writeText(fileCode);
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
                                          {isPersonalScope
                                            ? "Meus Arquivos (Privado)"
                                            : "Compartilhados"}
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
                                        window.open(
                                          withAuthMediaUrl(docFile.download_url),
                                          "_blank"
                                        );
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
                <div className="rounded-lg border border-border bg-card p-4 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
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
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        E-mail Principal
                      </label>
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
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        Celular
                      </label>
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
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        WhatsApp
                      </label>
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
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        Telefone Fixo
                      </label>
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
                        rows={4}
                        value={form.notes}
                        onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))}
                        placeholder="Anotações relevantes sobre este cadastro..."
                        className="w-full rounded-md border border-input bg-background px-3 py-2 text-xs text-foreground focus:outline-none focus:ring-2 focus:ring-primary/30"
                      />
                    </div>

                    {person?.organization_contacts && person.organization_contacts.length > 0 && (
                      <div
                        data-testid="person-organization-contacts-section"
                        className="md:col-span-12 rounded-lg border border-border bg-muted/20 p-3 space-y-2"
                      >
                        <div className="text-xs font-semibold text-foreground">
                          Contatos vinculados a esta Organização (Conversa)
                        </div>
                        <div className="divide-y divide-border rounded-md border border-border bg-background">
                          {person.organization_contacts.map((oc) => (
                            <div
                              key={oc.id}
                              className="flex items-center justify-between gap-2 px-3 py-2 text-xs"
                            >
                              <div className="min-w-0">
                                <div className="font-medium text-foreground truncate">
                                  {oc.name}
                                </div>
                                <div className="text-[11px] font-mono text-muted-foreground truncate">
                                  {oc.phone || oc.wa_identity} · {oc.channel}
                                </div>
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* TAB 4: ENDEREÇO (BRASILAPI CEP) */}
              {activeTab === "address" && (
                <div className="rounded-lg border border-border bg-card p-4 space-y-4">
                  <div className="flex items-center justify-between">
                    <div className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                      Localização & Endereço (Enriquecimento via BrasilAPI CEP)
                    </div>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      onClick={() => void handleEnrichCep()}
                      disabled={enrichingCep}
                    >
                      <IconSearch size={14} className="mr-1.5" />
                      {enrichingCep ? "Buscando CEP..." : "Buscar CEP"}
                    </Button>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-12 gap-3">
                    <div className="md:col-span-3">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        CEP
                      </label>
                      <ClearableInput
                        value={form.addr_postcode}
                        onChange={(e) => setForm((p) => ({ ...p, addr_postcode: e.target.value }))}
                        onClear={() => setForm((p) => ({ ...p, addr_postcode: "" }))}
                        onBlur={() => void handleEnrichCep()}
                        placeholder="00000-000"
                      />
                    </div>

                    <div className="md:col-span-6">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        Logradouro
                      </label>
                      <ClearableInput
                        uppercase
                        value={form.addr_street}
                        onChange={(e) => setForm((p) => ({ ...p, addr_street: e.target.value }))}
                        onClear={() => setForm((p) => ({ ...p, addr_street: "" }))}
                        placeholder="Rua, Avenida, Alameda..."
                      />
                    </div>

                    <div className="md:col-span-3">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        Número
                      </label>
                      <ClearableInput
                        uppercase
                        value={form.addr_number}
                        onChange={(e) => setForm((p) => ({ ...p, addr_number: e.target.value }))}
                        onClear={() => setForm((p) => ({ ...p, addr_number: "" }))}
                        placeholder="Ex: 120, S/N"
                      />
                    </div>

                    <div className="md:col-span-4">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        Complemento
                      </label>
                      <ClearableInput
                        uppercase
                        value={form.addr_complement}
                        onChange={(e) =>
                          setForm((p) => ({ ...p, addr_complement: e.target.value }))
                        }
                        onClear={() => setForm((p) => ({ ...p, addr_complement: "" }))}
                        placeholder="Sala, Bloco, Apto..."
                      />
                    </div>

                    <div className="md:col-span-4">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        Bairro
                      </label>
                      <ClearableInput
                        uppercase
                        value={form.addr_neighborhood}
                        onChange={(e) =>
                          setForm((p) => ({ ...p, addr_neighborhood: e.target.value }))
                        }
                        onClear={() => setForm((p) => ({ ...p, addr_neighborhood: "" }))}
                        placeholder="Bairro"
                      />
                    </div>

                    <div className="md:col-span-3">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        Cidade
                      </label>
                      <ClearableInput
                        uppercase
                        value={form.addr_city}
                        onChange={(e) => setForm((p) => ({ ...p, addr_city: e.target.value }))}
                        onClear={() => setForm((p) => ({ ...p, addr_city: "" }))}
                        placeholder="Município"
                      />
                    </div>

                    <div className="md:col-span-1">
                      <label className="block font-normal text-muted-foreground text-xs mb-1">
                        UF
                      </label>
                      <ClearableInput
                        uppercase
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

              {activeTab === "financial" && (
                workspaceId && (form.id || personId) ? (
                  <div
                    className="grid grid-cols-1 md:grid-cols-[210px_minmax(0,1fr)] gap-4 items-start"
                    data-testid="person-financial-layout"
                  >
                    <aside
                      aria-label="Menu Financeiro"
                      className="rounded-xl border border-border bg-card p-2.5 space-y-1 md:sticky md:top-0"
                    >
                      <div className="px-2.5 pt-1 pb-1.5 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                        Financeiro
                      </div>
                      <button
                        type="button"
                        data-testid="person-financial-nav-statement"
                        onClick={() => setFinancialSubTab("statement")}
                        className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] transition-colors ${
                          financialSubTab === "statement"
                            ? "bg-primary/10 text-primary font-semibold"
                            : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                        }`}
                      >
                        <IconReceipt size={15} className="shrink-0" />
                        <span>Extrato</span>
                      </button>
                      <button
                        type="button"
                        data-testid="person-financial-nav-accounts"
                        onClick={() => setFinancialSubTab("accounts")}
                        className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-[13px] transition-colors ${
                          financialSubTab === "accounts"
                            ? "bg-primary/10 text-primary font-semibold"
                            : "text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                        }`}
                      >
                        <IconQrcode size={15} className="shrink-0" />
                        <span>Contas &amp; PIX</span>
                      </button>
                    </aside>

                    <div className="min-w-0">
                      {financialSubTab === "statement" ? (
                        <PersonFinancialStatementSection
                          workspaceId={workspaceId}
                          personId={(form.id || personId) as string}
                          personName={form.name || loadedPerson?.name || undefined}
                          canEdit={currentUserRole !== "viewer"}
                          onNavigateToFinancas={(path) => {
                            onClose();
                            navigate(path);
                          }}
                          onSubModalOpenChange={setFinancialSubModalOpen}
                          onChanged={() => void onUserAccessChanged?.()}
                        />
                      ) : (
                        <div className="rounded-xl border border-border bg-card p-4 space-y-4">
                          <div className="flex items-center gap-2 text-xs font-bold text-foreground border-b border-border pb-2">
                            <IconCurrencyDollar size={16} className="text-primary" />
                            <span>Chaves PIX &amp; Contas Bancárias (1:N)</span>
                          </div>
                          <PersonFinancialAccountsSection
                            workspaceId={workspaceId}
                            personId={(form.id || personId) as string}
                            canEdit={currentUserRole !== "viewer"}
                          />
                        </div>
                      )}
                    </div>
                  </div>
                ) : (
                  <div className="rounded-xl border border-border bg-card p-4 space-y-4">
                    <div className="flex items-center gap-2 text-xs font-bold text-foreground border-b border-border pb-2">
                      <IconCurrencyDollar size={16} className="text-primary" />
                      <span>Financeiro</span>
                    </div>
                    <div className="rounded-lg border border-border bg-muted/20 p-4 text-xs text-muted-foreground">
                      Salve o cadastro principal da Pessoa primeiro para consultar o Extrato financeiro e gerenciar Chaves PIX e Contas Bancárias.
                    </div>
                  </div>
                )
              )}
            </>
          )}
        </form>
      </Modal>

      <Modal
        open={inviteModalOpen && Boolean(inviteResult)}
        onClose={() => setInviteModalOpen(false)}
        size="sm"
        icon={<IconLink size={17} />}
        title="Link Temporário de Auto-Cadastro (24h)"
      >
        {inviteResult && (
          <div className="space-y-4 text-xs">
            <p className="text-muted-foreground leading-relaxed">
              Compartilhe este link temporário (válido por 24 horas) para preenchimento externo de
              cadastro de pessoa:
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
                  void navigator.clipboard.writeText(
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
        )}
      </Modal>

      <PersonAccessDataDialog person={accessData} onClose={() => setAccessData(null)} />

      <PersonUserAccessModal
        open={Boolean(userAccessPerson)}
        person={userAccessPerson}
        workspaceId={workspaceId}
        currentUserRole={currentUserRole}
        onClose={() => setUserAccessPerson(null)}
        onBeforeNavigateAway={onClose}
        onCompleted={async (fb: PersonUserAccessFeedback) => {
          setLocalFeedback(fb);
          onFeedback?.(fb);
          const idToRefresh = form.id || loadedPerson?.id || personId;
          if (idToRefresh) {
            try {
              const refreshed = await reloadPersonRecord(idToRefresh);
              if (refreshed) {
                setLoadedPerson(refreshed);
                setForm(personToForm(refreshed));
              }
            } catch {
              // ignore
            }
          }
          await onUserAccessChanged?.();
        }}
      />

      {personAttachmentModalOpen &&
        workspaceId &&
        typeof document !== "undefined" &&
        createPortal(
          <AttachmentModal
            open={personAttachmentModalOpen}
            onClose={() => {
              setPersonAttachmentModalOpen(false);
              setActivePersonDocFile(null);
            }}
            workspaceId={workspaceId}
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
              void onUserAccessChanged?.();
            }}
            onDeleted={() => {
              if (form.id) void fetchPersonLinkedFiles(form.id);
              void onUserAccessChanged?.();
            }}
          />,
          document.body
        )}
    </>
  );
};
export default PersonFormModal;
