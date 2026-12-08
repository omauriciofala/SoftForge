import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconAddressBook,
  IconBuilding,
  IconCheck,
  IconCopy,
  IconLink,
  IconLinkOff,
  IconPlus,
  IconRefresh,
  IconSearch,
  IconSend,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import {
  INVITE_ROLE_DEFINITIONS,
  type PessoasInviteRead,
  createRegistrationInvite,
  formatCpfCnpj,
  isValidCnpj,
  isValidCpfCnpj,
  normalizePersonNameUppercase,
  onlyDigits,
} from "@/features/pessoas_todas/pessoasApi";
import { ChatFormattedBody } from "@/features/conversa_inbox/components/ChatFormattedBody";
import {
  extractCleanContactNames,
  formatInviteValidityLabel,
  renderMessageTemplate,
  resolveAutoCadastroTemplateBody,
  useConversaMessageTemplates,
  useSafeActiveWorkspaceName,
  useSafeCurrentAgentName,
} from "@/features/conversa_inbox/conversaMessageTemplatesApi";

export interface ConversaContactItem {
  id: string;
  workspace_id?: string;
  name: string;
  slug?: string;
  name_source: string;
  phone?: string | null;
  wa_identity: string;
  channel: string;
  source?: string;
  ficha: Record<string, string>;
  notes?: string | null;
  avatar_url?: string | null;
  person_id?: string | null;
  person_name?: string | null;
  person_code?: number | null;
  person_doc_num?: string | null;
  organization_person_id?: string | null;
  organization_person_name?: string | null;
  organization_person_code?: number | null;
  organization_person_doc_num?: string | null;
  favorite_folder_id?: string | null;
  favorite_folder_name?: string | null;
  favorite_folder_slug?: string | null;
  created_at?: string;
}

interface PersonLookupItem {
  id: string;
  code: number;
  name: string;
  profile_name: string | null;
  doc_num: string | null;
  person_type: "PF" | "PJ" | "ND";
}

interface BrasilApiCnpjResponse {
  razao_social?: string | null;
  nome_fantasia?: string | null;
  email?: string | null;
}

const MIN_SEARCH_CHARS = 3;
const SEARCH_DEBOUNCE_MS = 300;

const PERSON_TYPE_OPTIONS: SearchableOption[] = [
  { value: "PF", label: "Pessoa Física (PF)" },
  { value: "PJ", label: "Pessoa Jurídica (PJ)" },
  { value: "ND", label: "Não Definido (ND)" },
];

function isRawPhoneOrPlaceholderName(raw: string): boolean {
  const clean = (raw || "").trim();
  if (!clean || clean === "~" || clean === "-" || clean === "Contato") {
    return true;
  }
  const stripped = clean.replace(/@(s\.whatsapp\.net|lid|c\.us)$/i, "");
  return !/[a-zA-ZÀ-ÿ]/.test(stripped);
}

export interface ConversaContactEditModalProps {
  open: boolean;
  workspaceId?: string;
  contact: ConversaContactItem | null;
  onClose: () => void;
  onSaved: (updatedContact: ConversaContactItem) => void | Promise<void>;
  onSendToChat?: (messageText: string) => void | Promise<void>;
}

/**
 * Modal único compartilhado ("Editar Contato & Vínculo com Pessoa"), reutilizado entre
 * `/crm/contatos` e o Drawer Ficha de `/crm/inbox`.
 */
export const ConversaContactEditModal: React.FC<ConversaContactEditModalProps> = ({
  open,
  workspaceId,
  contact,
  onClose,
  onSaved,
  onSendToChat,
}) => {
  const safeAgentName = useSafeCurrentAgentName();
  const safeWorkspaceName = useSafeActiveWorkspaceName();

  const [editName, setEditName] = useState("");
  const [editPhone, setEditPhone] = useState("");
  const [syncedModalKey, setSyncedModalKey] = useState<string | null>(null);

  const [selectedPersonId, setSelectedPersonId] = useState<string | null>(null);
  const [selectedPersonSnapshot, setSelectedPersonSnapshot] = useState<PersonLookupItem | null>(
    null
  );
  const [personSearch, setPersonSearch] = useState("");
  const [personResults, setPersonResults] = useState<PersonLookupItem[]>([]);
  const [loadingPersonSearch, setLoadingPersonSearch] = useState(false);
  const [personQueryCompleted, setPersonQueryCompleted] = useState("");

  const [selectedOrganizationId, setSelectedOrganizationId] = useState<string | null>(null);
  const [selectedOrgSnapshot, setSelectedOrgSnapshot] = useState<PersonLookupItem | null>(null);
  const [orgSearch, setOrgSearch] = useState("");
  const [orgPjOnly, setOrgPjOnly] = useState(true);
  const [orgResults, setOrgResults] = useState<PersonLookupItem[]>([]);
  const [loadingOrgSearch, setLoadingOrgSearch] = useState(false);

  const [inviteRoles, setInviteRoles] = useState<string[]>(["contact", "customer"]);
  const [inviteHours, setInviteHours] = useState<24 | 48 | 168>(24);
  const [generatingInvite, setGeneratingInvite] = useState(false);
  const [generatedInvite, setGeneratedInvite] = useState<PessoasInviteRead | null>(null);
  const [copiedInvite, setCopiedInvite] = useState(false);
  const [copiedInviteMessage, setCopiedInviteMessage] = useState(false);
  const [sendingInvite, setSendingInvite] = useState(false);
  const [sentInvite, setSentInvite] = useState(false);
  const [inviteError, setInviteError] = useState<string | null>(null);

  const [inlineCreateOpen, setInlineCreateOpen] = useState(false);
  const [quickPersonName, setQuickPersonName] = useState("");
  const [quickPersonType, setQuickPersonType] = useState<"PF" | "PJ" | "ND">("PF");
  const [quickPersonDoc, setQuickPersonDoc] = useState("");
  const [quickPersonEmail, setQuickPersonEmail] = useState("");
  const [quickCreating, setQuickCreating] = useState(false);
  const [quickCreatedNote, setQuickCreatedNote] = useState<string | null>(null);
  const [cnpjLookupLoading, setCnpjLookupLoading] = useState(false);
  const [cnpjLookupNote, setCnpjLookupNote] = useState<string | null>(null);
  const lastCnpjQueriedRef = useRef<string | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !contact) {
      setSyncedModalKey(null);
      return;
    }
    setSyncedModalKey(`${contact.id}:${contact.person_id || ""}`);
    setModalError(null);
    setEditName(contact.name);
    setEditPhone(contact.phone || "");

    setSelectedPersonId(contact.person_id || null);
    setSelectedPersonSnapshot(
      contact.person_id && contact.person_name
        ? {
            id: contact.person_id,
            code: contact.person_code ?? 0,
            name: contact.person_name,
            profile_name: null,
            doc_num: contact.person_doc_num ?? null,
            person_type: "ND",
          }
        : null
    );
    setPersonSearch("");
    setPersonResults([]);
    setLoadingPersonSearch(false);
    setPersonQueryCompleted("");

    setSelectedOrganizationId(contact.organization_person_id || null);
    setSelectedOrgSnapshot(
      contact.organization_person_id && contact.organization_person_name
        ? {
            id: contact.organization_person_id,
            code: contact.organization_person_code ?? 0,
            name: contact.organization_person_name,
            profile_name: null,
            doc_num: contact.organization_person_doc_num ?? null,
            person_type: "PJ",
          }
        : null
    );
    setOrgSearch("");
    setOrgPjOnly(true);
    setOrgResults([]);
    setLoadingOrgSearch(false);

    setInviteRoles(["contact", "customer"]);
    setInviteHours(24);
    setGeneratingInvite(false);
    setGeneratedInvite(null);
    setCopiedInvite(false);
    setCopiedInviteMessage(false);
    setSendingInvite(false);
    setSentInvite(false);
    setInviteError(null);

    setInlineCreateOpen(false);
    setQuickPersonName(isRawPhoneOrPlaceholderName(contact.name) ? "" : contact.name);
    setQuickPersonType("PF");
    setQuickPersonDoc("");
    setQuickPersonEmail("");
    setQuickCreating(false);
    setQuickCreatedNote(null);
    setCnpjLookupLoading(false);
    setCnpjLookupNote(null);
    lastCnpjQueriedRef.current = null;
  }, [open, contact]);

  // Busca sob demanda de Pessoa (/pes) com gate estrito de 3 caracteres + debounce ~300ms
  useEffect(() => {
    if (!open || !workspaceId) return;
    const trimmed = personSearch.trim();
    if (trimmed.length < MIN_SEARCH_CHARS) {
      setPersonResults([]);
      setLoadingPersonSearch(false);
      setPersonQueryCompleted("");
      return;
    }

    let cancelled = false;
    setLoadingPersonSearch(true);
    const timer = window.setTimeout(async () => {
      try {
        const res = await AXIOS_INSTANCE.get<PersonLookupItem[]>(
          `/api/v1/workspaces/${workspaceId}/conversa/contacts/person-lookup`,
          { params: { q: trimmed, limit: 8 } }
        );
        if (cancelled) return;
        setPersonResults(res.data || []);
        setPersonQueryCompleted(trimmed);
      } catch (err) {
        if (!cancelled) {
          console.error("Erro ao buscar pessoas:", err);
          setPersonResults([]);
          setPersonQueryCompleted(trimmed);
        }
      } finally {
        if (!cancelled) setLoadingPersonSearch(false);
      }
    }, SEARCH_DEBOUNCE_MS);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [open, workspaceId, personSearch]);

  // Busca sob demanda de Organização (N:1) com gate estrito de 3 caracteres + debounce ~300ms
  useEffect(() => {
    if (!open || !workspaceId) return;
    const trimmed = orgSearch.trim();
    if (trimmed.length < MIN_SEARCH_CHARS) {
      setOrgResults([]);
      setLoadingOrgSearch(false);
      return;
    }

    let cancelled = false;
    setLoadingOrgSearch(true);
    const timer = window.setTimeout(async () => {
      try {
        const params: Record<string, string | number> = { q: trimmed, limit: 6 };
        if (orgPjOnly) params.person_type = "PJ";
        const res = await AXIOS_INSTANCE.get<PersonLookupItem[]>(
          `/api/v1/workspaces/${workspaceId}/conversa/contacts/person-lookup`,
          { params }
        );
        if (cancelled) return;
        setOrgResults(res.data || []);
      } catch (err) {
        if (!cancelled) {
          console.error("Erro ao buscar organizações:", err);
          setOrgResults([]);
        }
      } finally {
        if (!cancelled) setLoadingOrgSearch(false);
      }
    }, SEARCH_DEBOUNCE_MS);

    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [open, workspaceId, orgSearch, orgPjOnly]);

  const lookupBrasilApiCnpj = useCallback(async (cnpjDigits: string, force = false) => {
    if (!isValidCnpj(cnpjDigits)) return;
    if (!force && lastCnpjQueriedRef.current === cnpjDigits) return;
    lastCnpjQueriedRef.current = cnpjDigits;
    setCnpjLookupLoading(true);
    setCnpjLookupNote(null);
    try {
      const res = await AXIOS_INSTANCE.get<BrasilApiCnpjResponse>(
        `/api/v1/brasilapi/cnpj/${cnpjDigits}`
      );
      const d = res.data;
      if (d?.razao_social) {
        setQuickPersonName(
          (prev) => prev.trim() || normalizePersonNameUppercase(d.razao_social) || ""
        );
      }
      if (d?.email) {
        setQuickPersonEmail((prev) => prev.trim() || d.email || "");
      }
      const preferredContact = (d?.nome_fantasia || d?.razao_social || "").trim();
      if (preferredContact) {
        setEditName((prev) => (isRawPhoneOrPlaceholderName(prev) ? preferredContact : prev));
      }
      if (d?.razao_social) {
        setCnpjLookupNote(`CNPJ consultado: ${d.razao_social}`);
      }
    } catch {
      setCnpjLookupNote("Não foi possível consultar o CNPJ na BrasilAPI. Preencha manualmente.");
    } finally {
      setCnpjLookupLoading(false);
    }
  }, []);

  const currentModalKey = open && contact ? `${contact.id}:${contact.person_id || ""}` : null;
  const shouldLoadAutoCadastroTemplate = Boolean(
    open &&
      workspaceId &&
      currentModalKey &&
      syncedModalKey === currentModalKey &&
      !selectedPersonId &&
      !inlineCreateOpen &&
      (generatingInvite || Boolean(generatedInvite))
  );
  const { data: messageTemplates } = useConversaMessageTemplates(
    workspaceId,
    shouldLoadAutoCadastroTemplate
  );

  const generatedInviteUrl = useMemo(() => {
    if (!generatedInvite) return "";
    const origin = typeof window !== "undefined" ? window.location.origin : "";
    return `${origin}${generatedInvite.registration_path}`;
  }, [generatedInvite]);

  const renderedInviteMessage = useMemo(() => {
    if (!generatedInviteUrl) return "";
    const templateBody = resolveAutoCadastroTemplateBody(messageTemplates);
    const { fullName, firstName } = extractCleanContactNames(editName || contact?.name);
    return renderMessageTemplate(templateBody, {
      link: generatedInviteUrl,
      nome_contato: fullName,
      primeiro_nome: firstName,
      validade: formatInviteValidityLabel(inviteHours),
      empresa: safeWorkspaceName,
      atendente: safeAgentName,
    });
  }, [
    generatedInviteUrl,
    messageTemplates,
    editName,
    contact?.name,
    inviteHours,
    safeWorkspaceName,
    safeAgentName,
  ]);

  const toggleInviteRole = (roleValue: string) => {
    setInviteRoles((prev) =>
      prev.includes(roleValue)
        ? prev.length > 1
          ? prev.filter((r) => r !== roleValue)
          : prev
        : [...prev, roleValue]
    );
  };

  const handleGenerateInlineInvite = async () => {
    if (!workspaceId || !contact || inviteRoles.length === 0) return;
    setGeneratingInvite(true);
    setInviteError(null);
    setCopiedInvite(false);
    setCopiedInviteMessage(false);
    setSentInvite(false);
    try {
      if (contact.person_id && selectedPersonId === null) {
        const unlinkPayload: Record<string, unknown> = { person_id: null };
        if (selectedOrganizationId !== (contact.organization_person_id || null)) {
          unlinkPayload.organization_person_id = selectedOrganizationId;
        }
        await AXIOS_INSTANCE.patch<ConversaContactItem>(
          `/api/v1/workspaces/${workspaceId}/conversa/contacts/${contact.id}`,
          unlinkPayload
        );
      }
      const created = await createRegistrationInvite(workspaceId, {
        roles: inviteRoles,
        expires_in_hours: inviteHours,
        conversa_contact_id: contact.id,
        invite_mode: "basic_person",
      });
      setGeneratedInvite(created);
    } catch (err: any) {
      setInviteError(
        err?.response?.data?.detail ||
          err?.response?.data?.message ||
          "Erro ao gerar link de auto-cadastro."
      );
    } finally {
      setGeneratingInvite(false);
    }
  };

  const handleCopyInlineInvite = async () => {
    if (!generatedInviteUrl) return;
    try {
      await navigator.clipboard.writeText(generatedInviteUrl);
      setCopiedInvite(true);
      setTimeout(() => setCopiedInvite(false), 2000);
    } catch {
      // Ignora erro de clipboard
    }
  };

  const handleCopyInlineInviteMessage = async () => {
    if (!renderedInviteMessage) return;
    try {
      await navigator.clipboard.writeText(renderedInviteMessage);
      setCopiedInviteMessage(true);
      setTimeout(() => setCopiedInviteMessage(false), 2000);
    } catch {
      // Ignora erro de clipboard
    }
  };

  const handleSendInlineInviteToChat = async () => {
    if (!renderedInviteMessage || !onSendToChat) return;
    setSendingInvite(true);
    setInviteError(null);
    try {
      await onSendToChat(renderedInviteMessage);
      setSentInvite(true);
    } catch {
      setInviteError("Não foi possível enviar o link no chat.");
    } finally {
      setSendingInvite(false);
    }
  };

  const trimmedPersonSearch = personSearch.trim();
  const trimmedOrgSearch = orgSearch.trim();
  const searchDigits = useMemo(() => onlyDigits(personSearch), [personSearch]);
  const hasSearchLetters = useMemo(() => /[a-zA-ZÀ-ÿ]/.test(personSearch), [personSearch]);
  const isCandidateDocLength =
    !hasSearchLetters && (searchDigits.length === 11 || searchDigits.length === 14);

  const exactDocMatch = useMemo(() => {
    if (!isCandidateDocLength) return null;
    return personResults.find((p) => onlyDigits(p.doc_num) === searchDigits) || null;
  }, [isCandidateDocLength, personResults, searchDigits]);

  const isDocInvalid = useMemo(() => {
    if (!isCandidateDocLength) return false;
    return !isValidCpfCnpj(searchDigits);
  }, [isCandidateDocLength, searchDigits]);

  const isNewValidDoc = useMemo(() => {
    if (!isCandidateDocLength || exactDocMatch || loadingPersonSearch) return false;
    if (personQueryCompleted !== trimmedPersonSearch) return false;
    return isValidCpfCnpj(searchDigits);
  }, [
    isCandidateDocLength,
    exactDocMatch,
    loadingPersonSearch,
    personQueryCompleted,
    trimmedPersonSearch,
    searchDigits,
  ]);

  const handleSelectPerson = (person: PersonLookupItem) => {
    setSelectedPersonId(person.id);
    setSelectedPersonSnapshot(person);
    setInlineCreateOpen(false);
    setQuickCreatedNote(null);
    setModalError(null);
    if (isRawPhoneOrPlaceholderName(editName)) {
      setEditName((person.profile_name || person.name).trim());
    }
  };

  const handleUnlinkPerson = () => {
    setSelectedPersonId(null);
    setSelectedPersonSnapshot(null);
    setQuickCreatedNote(null);
  };

  const handleSelectOrg = (org: PersonLookupItem) => {
    setSelectedOrganizationId(org.id);
    setSelectedOrgSnapshot(org);
  };

  const handleUnlinkOrg = () => {
    setSelectedOrganizationId(null);
    setSelectedOrgSnapshot(null);
  };

  const openQuickCreate = (prefillDocDigits = "") => {
    const isPj = prefillDocDigits.length === 14;
    setInlineCreateOpen(true);
    setQuickCreatedNote(null);
    setQuickPersonDoc(prefillDocDigits ? formatCpfCnpj(prefillDocDigits) : "");
    setQuickPersonType(isPj ? "PJ" : "PF");
    setQuickPersonName(
      isRawPhoneOrPlaceholderName(editName) ? "" : normalizePersonNameUppercase(editName)
    );
    setQuickPersonEmail("");
    setCnpjLookupNote(null);
    setModalError(null);
    if (isPj) {
      void lookupBrasilApiCnpj(prefillDocDigits);
    }
  };

  const handleQuickDocChange = (raw: string) => {
    const digits = onlyDigits(raw).slice(0, 14);
    setQuickPersonDoc(
      digits.length === 11 || digits.length === 14 ? formatCpfCnpj(digits) : raw
    );
    if (digits.length === 11) {
      setQuickPersonType("PF");
      setCnpjLookupNote(null);
    } else if (digits.length === 14) {
      setQuickPersonType("PJ");
      if (isValidCnpj(digits)) {
        void lookupBrasilApiCnpj(digits);
      }
    }
  };

  const quickDocDigits = onlyDigits(quickPersonDoc);
  const quickDocIsValid = isValidCpfCnpj(quickDocDigits);

  const validateQuickPersonFields = (): boolean => {
    if (!quickPersonName.trim()) {
      setModalError("Informe o Nome Completo ou Razão Social da nova Pessoa.");
      return false;
    }
    if (!quickDocIsValid) {
      setModalError("Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido para cadastrar.");
      return false;
    }
    return true;
  };

  // Cadastro rápido inline sem sair do modal: cria a Pessoa e vincula automaticamente ao Contato
  const handleQuickCreateAndLink = async () => {
    if (!workspaceId || !contact || !editName.trim()) {
      setModalError("Informe o Nome do Contato antes de cadastrar a Pessoa.");
      return;
    }
    if (!validateQuickPersonFields()) return;

    setQuickCreating(true);
    setModalError(null);
    try {
      const payload: Record<string, unknown> = {
        name: editName.trim(),
        phone: editPhone.trim() || null,
        create_person: {
          name: normalizePersonNameUppercase(quickPersonName),
          person_type: quickPersonType,
          doc_num: quickDocDigits,
          email: quickPersonEmail.trim() || null,
        },
      };
      if (selectedOrganizationId !== (contact.organization_person_id || null)) {
        payload.organization_person_id = selectedOrganizationId;
      }

      const res = await AXIOS_INSTANCE.patch<ConversaContactItem>(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts/${contact.id}`,
        payload
      );
      const updated = res.data;
      setSelectedPersonId(updated.person_id || null);
      if (updated.person_id) {
        setSelectedPersonSnapshot({
          id: updated.person_id,
          code: updated.person_code ?? 0,
          name: updated.person_name || normalizePersonNameUppercase(quickPersonName),
          profile_name: updated.name,
          doc_num: updated.person_doc_num || quickDocDigits,
          person_type: quickPersonType,
        });
      }
      setEditName(updated.name);
      setInlineCreateOpen(false);
      setQuickCreatedNote("Pessoa cadastrada e vinculada ao contato.");
    } catch (err: any) {
      setModalError(
        err?.response?.data?.message ||
          err?.response?.data?.detail ||
          "Erro ao cadastrar Pessoa e vincular ao contato."
      );
    } finally {
      setQuickCreating(false);
    }
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !contact || !editName.trim()) return;

    if (inlineCreateOpen && !validateQuickPersonFields()) {
      return;
    }

    setSubmitting(true);
    setModalError(null);
    try {
      const payload: Record<string, unknown> = {
        name: editName.trim(),
        phone: editPhone.trim() || null,
      };

      if (inlineCreateOpen) {
        payload.create_person = {
          name: quickPersonName.trim(),
          person_type: quickPersonType,
          doc_num: quickDocDigits,
          email: quickPersonEmail.trim() || null,
        };
      } else {
        payload.person_id = selectedPersonId;
      }

      if (selectedOrganizationId !== (contact.organization_person_id || null)) {
        payload.organization_person_id = selectedOrganizationId;
      }

      const res = await AXIOS_INSTANCE.patch<ConversaContactItem>(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts/${contact.id}`,
        payload
      );
      await onSaved(res.data);
    } catch (err: any) {
      setModalError(
        err?.response?.data?.message ||
          err?.response?.data?.detail ||
          "Erro ao atualizar contato e vínculo com Pessoa."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={open && Boolean(contact)}
      onClose={() => {
        setModalError(null);
        onClose();
      }}
      size="md"
      icon={<IconAddressBook size={18} />}
      title="Editar Contato & Vínculo com Pessoa"
      subtitle="Gerencie os dados do contato, vínculo com Pessoa (/pes) e Organização."
      footer={
        <div className="flex w-full items-center justify-end gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              setModalError(null);
              onClose();
            }}
          >
            Cancelar
          </Button>
          <Button
            type="submit"
            form="edit-conversa-contact-form"
            size="sm"
            disabled={submitting || quickCreating || !editName.trim()}
          >
            {submitting ? "Salvando..." : "Salvar"}
          </Button>
        </div>
      }
    >
      <form
        id="edit-conversa-contact-form"
        onSubmit={handleSaveEdit}
        className="space-y-4"
      >
        {modalError ? (
          <div
            role="alert"
            className="rounded-md border border-destructive/20 bg-destructive/10 p-2.5 text-xs text-destructive"
          >
            {modalError}
          </div>
        ) : null}

        {/* 1. Dados do Contato */}
        <section data-testid="contact-data-section" className="space-y-2.5">
          <div className="text-xs font-semibold text-foreground">
            1. Dados do Contato
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Nome do Contato *
              </label>
              <ClearableInput
                placeholder="Nome exibido no Conversa"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                onClear={() => setEditName("")}
                required
              />
            </div>

            <div className="space-y-1">
              <label className="text-xs font-normal text-muted-foreground">
                Telefone
              </label>
              <ClearableInput
                placeholder="Ex: 5511999998888"
                value={editPhone}
                onChange={(e) => setEditPhone(e.target.value)}
                onClear={() => setEditPhone("")}
              />
            </div>
          </div>
        </section>

        {/* 2. Vínculo com Pessoa (/pes) */}
        <section
          data-testid="person-link-section"
          className="rounded-lg border border-border bg-muted/15 p-3 space-y-2.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-semibold text-foreground">
              2. Vínculo com Pessoa (/pes)
            </div>
            {!inlineCreateOpen ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                data-testid="open-quick-person-btn"
                onClick={() => openQuickCreate()}
                className="h-7 px-2 text-[11px] gap-1"
              >
                <IconPlus size={13} />
                <span>Cadastrar nova pessoa</span>
              </Button>
            ) : null}
          </div>

          {quickCreatedNote ? (
            <div
              data-testid="quick-person-created-note"
              className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1.5 text-[11px] text-emerald-700 dark:text-emerald-300"
            >
              {quickCreatedNote}
            </div>
          ) : null}

          {selectedPersonSnapshot && !inlineCreateOpen ? (
            <div
              data-testid="linked-person-card"
              className="flex items-center justify-between gap-2 rounded-md border border-primary/30 bg-background px-3 py-2"
            >
              <div className="min-w-0">
                <div className="text-xs font-semibold text-foreground truncate">
                  {selectedPersonSnapshot.code ? `#${selectedPersonSnapshot.code} — ` : ""}
                  {selectedPersonSnapshot.name}
                  {selectedPersonSnapshot.doc_num
                    ? ` · ${formatCpfCnpj(selectedPersonSnapshot.doc_num)}`
                    : ""}
                </div>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={handleUnlinkPerson}
                title="Desvincular Pessoa deste Contato"
                className="h-7 px-2 text-xs gap-1 shrink-0"
              >
                <IconLinkOff size={13} />
                <span>Desvincular</span>
              </Button>
            </div>
          ) : null}

          {inlineCreateOpen ? (
            <div
              data-testid="inline-quick-person-form"
              className="space-y-2.5 rounded-md border border-border bg-background p-3"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-foreground">
                  Cadastro rápido de Pessoa
                </span>
                <div className="flex items-center gap-1.5">
                  {quickDocDigits.length === 14 && isValidCnpj(quickDocDigits) ? (
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      disabled={cnpjLookupLoading}
                      onClick={() => void lookupBrasilApiCnpj(quickDocDigits, true)}
                      className="h-7 px-2 text-[11px] gap-1"
                    >
                      <IconRefresh
                        size={13}
                        className={cnpjLookupLoading ? "animate-spin" : ""}
                      />
                      <span>Reconsultar CNPJ</span>
                    </Button>
                  ) : null}
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    onClick={() => setInlineCreateOpen(false)}
                    className="h-7 px-2 text-[11px]"
                  >
                    Cancelar
                  </Button>
                </div>
              </div>

              {cnpjLookupLoading ? (
                <div className="text-[11px] text-primary">
                  Consultando dados do CNPJ na BrasilAPI...
                </div>
              ) : cnpjLookupNote ? (
                <div className="text-[11px] text-muted-foreground">{cnpjLookupNote}</div>
              ) : null}

              <div className="space-y-1">
                <label className="text-xs font-normal text-muted-foreground">
                  Nome Completo / Razão Social *
                </label>
                <ClearableInput
                  className="uppercase placeholder:normal-case"
                  placeholder="Ex: Maria Aparecida Souza ou Empresa S.A."
                  value={quickPersonName}
                  onChange={(e) => setQuickPersonName(e.target.value)}
                  onBlur={() => setQuickPersonName((v) => normalizePersonNameUppercase(v))}
                  onClear={() => setQuickPersonName("")}
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div className="space-y-1">
                  <label className="text-xs font-normal text-muted-foreground">
                    CPF / CNPJ *
                  </label>
                  <ClearableInput
                    placeholder="CPF (11) ou CNPJ (14 dígitos)"
                    value={quickPersonDoc}
                    onChange={(e) => handleQuickDocChange(e.target.value)}
                    onClear={() => handleQuickDocChange("")}
                  />
                  {quickDocDigits.length > 0 && !quickDocIsValid ? (
                    <p className="text-[11px] text-destructive">
                      Informe um CPF ou CNPJ válido.
                    </p>
                  ) : null}
                </div>

                <div className="space-y-1">
                  <label className="text-xs font-normal text-muted-foreground">
                    Tipo de Pessoa
                  </label>
                  <SearchableSelect
                    options={PERSON_TYPE_OPTIONS}
                    value={quickPersonType}
                    onChange={(v) => setQuickPersonType((v as "PF" | "PJ" | "ND") || "PF")}
                    placeholder="Tipo"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-[1fr_auto] items-end gap-2">
                <div className="space-y-1">
                  <label className="text-xs font-normal text-muted-foreground">
                    E-mail Principal (Opcional)
                  </label>
                  <ClearableInput
                    type="email"
                    placeholder="contato@empresa.com"
                    value={quickPersonEmail}
                    onChange={(e) => setQuickPersonEmail(e.target.value)}
                    onClear={() => setQuickPersonEmail("")}
                  />
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  disabled={quickCreating || submitting}
                  data-testid="quick-person-submit-btn"
                  onClick={() => void handleQuickCreateAndLink()}
                  className="h-9 px-3 text-xs gap-1.5"
                >
                  <IconCheck size={14} />
                  <span>{quickCreating ? "Vinculando..." : "Cadastrar e vincular"}</span>
                </Button>
              </div>
            </div>
          ) : (
            <>
              <ClearableInput
                aria-label="Buscar Pessoa por nome, perfil, código ou CPF/CNPJ"
                placeholder="Digite 3+ caracteres (nome, código ou CPF/CNPJ)..."
                leftIcon={<IconSearch size={14} />}
                value={personSearch}
                onChange={(e) => setPersonSearch(e.target.value)}
                onClear={() => setPersonSearch("")}
              />

              {isDocInvalid ? (
                <div
                  role="alert"
                  className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-destructive"
                >
                  CPF ou CNPJ inválido. Verifique os dígitos verificadores para cadastrar.
                </div>
              ) : null}

              {exactDocMatch ? (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs">
                  <div className="min-w-0">
                    <span className="font-semibold text-foreground">
                      #{exactDocMatch.code} — {exactDocMatch.name}
                    </span>
                    <span className="ml-2 text-muted-foreground">
                      {formatCpfCnpj(exactDocMatch.doc_num)}
                    </span>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    onClick={() => handleSelectPerson(exactDocMatch)}
                    className="h-7 px-2.5 text-xs gap-1"
                  >
                    <IconCheck size={13} />
                    <span>Vincular Pessoa</span>
                  </Button>
                </div>
              ) : null}

              {isNewValidDoc ? (
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-primary/30 bg-primary/5 px-3 py-2 text-xs">
                  <span className="text-foreground">
                    Documento válido ({formatCpfCnpj(searchDigits)}) ainda não cadastrado.
                  </span>
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => openQuickCreate(searchDigits)}
                    className="h-7 px-2.5 text-xs gap-1"
                  >
                    <IconPlus size={13} />
                    <span>Cadastrar nova Pessoa com este CPF/CNPJ</span>
                  </Button>
                </div>
              ) : null}

              {trimmedPersonSearch.length < MIN_SEARCH_CHARS ? (
                <p
                  data-testid="person-search-min-chars-hint"
                  className="text-[11px] text-muted-foreground"
                >
                  Digite ao menos 3 caracteres para buscar pessoas.
                </p>
              ) : (
                <div
                  data-testid="person-search-results"
                  className="divide-y divide-border rounded-md border border-border bg-background"
                >
                  {loadingPersonSearch ? (
                    <div className="px-3 py-2 text-xs text-muted-foreground">
                      Buscando pessoas...
                    </div>
                  ) : personResults.length === 0 ? (
                    <div className="px-3 py-2 text-xs text-muted-foreground">
                      {isNewValidDoc
                        ? "Nenhuma Pessoa encontrada. Use o botão acima para cadastrar."
                        : "Nenhuma Pessoa encontrada para a busca."}
                    </div>
                  ) : (
                    personResults.map((p) => {
                      const isSelected = p.id === selectedPersonId;
                      return (
                        <button
                          key={p.id}
                          type="button"
                          onClick={() => handleSelectPerson(p)}
                          className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs transition-colors hover:bg-muted/50 ${
                            isSelected ? "bg-primary/5 font-semibold text-primary" : "text-foreground"
                          }`}
                        >
                          <span className="min-w-0 truncate">
                            #{p.code} — {p.name}
                            {p.profile_name && p.profile_name !== p.name
                              ? ` (${p.profile_name})`
                              : ""}
                            {p.doc_num ? ` · ${formatCpfCnpj(p.doc_num)}` : ""}
                          </span>
                          <span className="shrink-0 text-[11px] font-medium text-primary">
                            {isSelected ? "Vinculada" : "Vincular"}
                          </span>
                        </button>
                      );
                    })
                  )}
                </div>
              )}
            </>
          )}

          {!selectedPersonId && !inlineCreateOpen ? (
            <div
              data-testid="inline-auto-cadastro-section"
              className="border-t border-border/70 pt-2.5 space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-[11px] font-medium text-muted-foreground flex items-center gap-1.5">
                  <IconLink size={13} className="text-primary" />
                  <span>Auto-cadastro (/c/...)</span>
                </div>
                <select
                  aria-label="Validade do link"
                  value={inviteHours}
                  onChange={(e) => setInviteHours(Number(e.target.value) as 24 | 48 | 168)}
                  className="h-7 rounded-md border border-input bg-background px-2 text-[11px]"
                >
                  <option value={24}>24 horas</option>
                  <option value={48}>48 horas</option>
                  <option value={168}>7 dias</option>
                </select>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {INVITE_ROLE_DEFINITIONS.slice(0, 5).map((r) => {
                  const active = inviteRoles.includes(r.value);
                  return (
                    <button
                      key={r.value}
                      type="button"
                      onClick={() => toggleInviteRole(r.value)}
                      className={`rounded-md border px-2 py-0.5 text-[11px] font-medium transition-colors ${
                        active
                          ? "border-primary bg-primary/10 text-primary"
                          : "border-border bg-background text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {r.label}
                    </button>
                  );
                })}
              </div>

              {inviteError ? (
                <div className="text-[11px] text-destructive">{inviteError}</div>
              ) : null}

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={generatingInvite}
                  onClick={() => void handleGenerateInlineInvite()}
                  className="h-7 px-2.5 text-xs gap-1.5"
                >
                  <IconLink size={13} />
                  <span>{generatingInvite ? "Gerando..." : "Gerar Link"}</span>
                </Button>

                {generatedInviteUrl ? (
                  <>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => void handleCopyInlineInvite()}
                      className="h-7 px-2.5 text-xs gap-1"
                    >
                      {copiedInvite ? <IconCheck size={13} /> : <IconCopy size={13} />}
                      <span>{copiedInvite ? "Copiado" : "Copiar"}</span>
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => void handleCopyInlineInviteMessage()}
                      data-testid="inline-copy-message-btn"
                      className="h-7 px-2.5 text-xs gap-1"
                    >
                      {copiedInviteMessage ? <IconCheck size={13} /> : <IconCopy size={13} />}
                      <span>{copiedInviteMessage ? "Mensagem copiada" : "Copiar mensagem"}</span>
                    </Button>
                    {onSendToChat ? (
                      <Button
                        type="button"
                        size="sm"
                        disabled={sendingInvite}
                        onClick={() => void handleSendInlineInviteToChat()}
                        className="h-7 px-2.5 text-xs gap-1"
                      >
                        <IconSend size={13} />
                        <span>
                          {sentInvite
                            ? "Enviado"
                            : sendingInvite
                              ? "Enviando..."
                              : "Enviar no chat"}
                        </span>
                      </Button>
                    ) : null}
                  </>
                ) : null}
              </div>

              {generatedInviteUrl ? (
                <div className="space-y-2">
                  <div
                    data-testid="inline-auto-cadastro-url"
                    className="rounded-md border border-border bg-background px-2.5 py-1.5 font-mono text-[11px] text-foreground break-all"
                  >
                    {generatedInviteUrl}
                  </div>
                  {renderedInviteMessage ? (
                    <div
                      data-testid="inline-auto-cadastro-message-preview"
                      className="rounded-md border border-primary/20 bg-primary/5 px-3 py-2 space-y-1"
                    >
                      <div className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
                        Prévia da mensagem
                      </div>
                      <ChatFormattedBody text={renderedInviteMessage} isOutbound={true} />
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : null}
        </section>

        {/* 3. Organização / Empresa (N:1) */}
        <section
          data-testid="organization-link-section"
          className="rounded-lg border border-border bg-muted/15 p-3 space-y-2.5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-xs font-semibold text-foreground flex items-center gap-1.5">
              <IconBuilding size={14} className="text-primary" />
              <span>3. Organização / Empresa (N:1)</span>
            </div>
            <label className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground cursor-pointer">
              <input
                type="checkbox"
                checked={orgPjOnly}
                onChange={(e) => setOrgPjOnly(e.target.checked)}
              />
              <span>Somente PJ</span>
            </label>
          </div>

          {selectedOrgSnapshot ? (
            <div
              data-testid="linked-organization-card"
              className="flex items-center justify-between gap-2 rounded-md border border-primary/30 bg-background px-3 py-2"
            >
              <div className="min-w-0">
                <div className="text-xs font-semibold text-foreground truncate">
                  {selectedOrgSnapshot.code ? `#${selectedOrgSnapshot.code} — ` : ""}
                  {selectedOrgSnapshot.name}
                  {selectedOrgSnapshot.doc_num
                    ? ` · ${formatCpfCnpj(selectedOrgSnapshot.doc_num)}`
                    : ""}
                </div>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={handleUnlinkOrg}
                className="h-7 px-2 text-xs gap-1 shrink-0"
              >
                <IconLinkOff size={13} />
                <span>Desvincular</span>
              </Button>
            </div>
          ) : null}

          <ClearableInput
            aria-label="Buscar Organização (PJ)"
            placeholder="Digite 3+ caracteres (empresa, código ou CNPJ)..."
            leftIcon={<IconSearch size={14} />}
            value={orgSearch}
            onChange={(e) => setOrgSearch(e.target.value)}
            onClear={() => setOrgSearch("")}
          />

          {trimmedOrgSearch.length < MIN_SEARCH_CHARS ? (
            <p
              data-testid="org-search-min-chars-hint"
              className="text-[11px] text-muted-foreground"
            >
              Digite ao menos 3 caracteres para buscar empresas.
            </p>
          ) : (
            <div
              data-testid="org-search-results"
              className="divide-y divide-border rounded-md border border-border bg-background"
            >
              {loadingOrgSearch ? (
                <div className="px-3 py-2 text-xs text-muted-foreground">
                  Buscando empresas...
                </div>
              ) : orgResults.length === 0 ? (
                <div className="px-3 py-2 text-xs text-muted-foreground">
                  Nenhuma Organização encontrada.
                </div>
              ) : (
                orgResults.map((org) => {
                  const isSelected = org.id === selectedOrganizationId;
                  return (
                    <button
                      key={org.id}
                      type="button"
                      onClick={() => handleSelectOrg(org)}
                      className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs transition-colors hover:bg-muted/50 ${
                        isSelected ? "bg-primary/5 font-semibold text-primary" : "text-foreground"
                      }`}
                    >
                      <span className="min-w-0 truncate">
                        #{org.code} — {org.name}
                        {org.doc_num ? ` · ${formatCpfCnpj(org.doc_num)}` : ""}
                      </span>
                      <span className="shrink-0 text-[11px] font-medium text-primary">
                        {isSelected ? "Vinculada" : "Vincular"}
                      </span>
                    </button>
                  );
                })
              )}
            </div>
          )}
        </section>
      </form>
    </Modal>
  );
};
