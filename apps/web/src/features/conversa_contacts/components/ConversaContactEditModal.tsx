import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  IconAddressBook,
  IconCheck,
  IconLinkOff,
  IconPlus,
  IconRefresh,
  IconSearch,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import {
  formatCpfCnpj,
  isValidCnpj,
  isValidCpfCnpj,
  onlyDigits,
} from "@/features/pessoas_todas/pessoasApi";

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

function normalizeSearchText(raw: string | null | undefined): string {
  return (raw || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .trim();
}

export interface ConversaContactEditModalProps {
  open: boolean;
  workspaceId?: string;
  contact: ConversaContactItem | null;
  onClose: () => void;
  onSaved: (updatedContact: ConversaContactItem) => void | Promise<void>;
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
}) => {
  const [editName, setEditName] = useState("");
  const [editPhone, setEditPhone] = useState("");
  const [selectedPersonId, setSelectedPersonId] = useState<string | null>(null);
  const [personSearch, setPersonSearch] = useState("");

  const [inlineCreateOpen, setInlineCreateOpen] = useState(false);
  const [quickPersonName, setQuickPersonName] = useState("");
  const [quickPersonType, setQuickPersonType] = useState<"PF" | "PJ" | "ND">("PF");
  const [quickPersonDoc, setQuickPersonDoc] = useState("");
  const [quickPersonEmail, setQuickPersonEmail] = useState("");
  const [cnpjLookupLoading, setCnpjLookupLoading] = useState(false);
  const [cnpjLookupNote, setCnpjLookupNote] = useState<string | null>(null);
  const lastCnpjQueriedRef = useRef<string | null>(null);

  const [personsCatalog, setPersonsCatalog] = useState<PersonLookupItem[]>([]);
  const [loadingPersons, setLoadingPersons] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const loadPersonsCatalog = useCallback(async () => {
    if (!workspaceId) return;
    setLoadingPersons(true);
    try {
      const res = await AXIOS_INSTANCE.get<PersonLookupItem[]>(
        `/api/v1/workspaces/${workspaceId}/pessoas/list`
      );
      setPersonsCatalog(res.data || []);
    } catch (err) {
      console.error("Erro ao carregar catálogo de Pessoas:", err);
    } finally {
      setLoadingPersons(false);
    }
  }, [workspaceId]);

  useEffect(() => {
    if (!open || !contact) return;
    setModalError(null);
    setEditName(contact.name);
    setEditPhone(contact.phone || "");
    setSelectedPersonId(contact.person_id || null);
    setPersonSearch("");
    setInlineCreateOpen(false);
    setQuickPersonName(isRawPhoneOrPlaceholderName(contact.name) ? "" : contact.name);
    setQuickPersonType("PF");
    setQuickPersonDoc("");
    setQuickPersonEmail("");
    setCnpjLookupLoading(false);
    setCnpjLookupNote(null);
    lastCnpjQueriedRef.current = null;
    void loadPersonsCatalog();
  }, [open, contact, loadPersonsCatalog]);

  const lookupBrasilApiCnpj = useCallback(
    async (cnpjDigits: string, force = false) => {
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
          setQuickPersonName((prev) => prev.trim() || d.razao_social || "");
        }
        if (d?.email) {
          setQuickPersonEmail((prev) => prev.trim() || d.email || "");
        }
        const preferredContact = (d?.nome_fantasia || d?.razao_social || "").trim();
        if (preferredContact) {
          setEditName((prev) => (isRawPhoneOrPlaceholderName(prev) ? preferredContact : prev));
        }
        if (d?.razao_social) {
          setCnpjLookupNote(`CNPJ consultado via BrasilAPI: ${d.razao_social}`);
        }
      } catch {
        setCnpjLookupNote("Não foi possível consultar o CNPJ na BrasilAPI. Preencha manualmente.");
      } finally {
        setCnpjLookupLoading(false);
      }
    },
    []
  );

  const selectedExistingPerson = useMemo(() => {
    if (!selectedPersonId) return null;
    const found = personsCatalog.find((p) => p.id === selectedPersonId);
    if (found) return found;
    if (contact?.person_id && contact.person_id === selectedPersonId && contact.person_name) {
      return {
        id: contact.person_id,
        code: contact.person_code ?? 0,
        name: contact.person_name,
        profile_name: null,
        doc_num: contact.person_doc_num ?? null,
        person_type: "ND" as const,
      };
    }
    return null;
  }, [personsCatalog, selectedPersonId, contact]);

  const searchDigits = useMemo(() => onlyDigits(personSearch), [personSearch]);
  const hasSearchLetters = useMemo(() => /[a-zA-ZÀ-ÿ]/.test(personSearch), [personSearch]);
  const isCandidateDocLength =
    !hasSearchLetters && (searchDigits.length === 11 || searchDigits.length === 14);

  const exactDocMatch = useMemo(() => {
    if (!isCandidateDocLength) return null;
    return personsCatalog.find((p) => onlyDigits(p.doc_num) === searchDigits) || null;
  }, [isCandidateDocLength, personsCatalog, searchDigits]);

  const isDocInvalid = useMemo(() => {
    if (!isCandidateDocLength) return false;
    return !isValidCpfCnpj(searchDigits);
  }, [isCandidateDocLength, searchDigits]);

  const isNewValidDoc = useMemo(() => {
    if (!isCandidateDocLength || exactDocMatch) return false;
    return isValidCpfCnpj(searchDigits);
  }, [isCandidateDocLength, exactDocMatch, searchDigits]);

  const filteredCatalog = useMemo(() => {
    const qText = normalizeSearchText(personSearch);
    const list = personsCatalog.filter((p) => {
      if (!qText && !searchDigits) return true;
      const hay = normalizeSearchText(`${p.name} ${p.profile_name || ""} ${p.code} #${p.code}`);
      if (qText && hay.includes(qText)) return true;
      if (searchDigits.length > 0 && onlyDigits(p.doc_num).includes(searchDigits)) return true;
      if (searchDigits.length > 0 && String(p.code).includes(searchDigits)) return true;
      return false;
    });
    return list.slice(0, 8);
  }, [personsCatalog, personSearch, searchDigits]);

  const handleSelectPerson = (person: PersonLookupItem) => {
    setSelectedPersonId(person.id);
    setInlineCreateOpen(false);
    setModalError(null);
    if (isRawPhoneOrPlaceholderName(editName)) {
      setEditName((person.profile_name || person.name).trim());
    }
  };

  const handleOpenInlineCreateFromSearch = () => {
    if (!isNewValidDoc) return;
    const isPj = searchDigits.length === 14;
    setSelectedPersonId(null);
    setInlineCreateOpen(true);
    setQuickPersonDoc(formatCpfCnpj(searchDigits));
    setQuickPersonType(isPj ? "PJ" : "PF");
    setQuickPersonName(isRawPhoneOrPlaceholderName(editName) ? "" : editName.trim());
    setQuickPersonEmail("");
    setCnpjLookupNote(null);
    setModalError(null);
    if (isPj) {
      void lookupBrasilApiCnpj(searchDigits);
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

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !contact || !editName.trim()) return;

    if (inlineCreateOpen) {
      if (!quickPersonName.trim()) {
        setModalError("Informe o Nome Completo ou Razão Social da nova Pessoa.");
        return;
      }
      if (!quickDocIsValid) {
        setModalError("Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido para cadastrar.");
        return;
      }
      const conflict = personsCatalog.find((p) => onlyDigits(p.doc_num) === quickDocDigits);
      if (conflict) {
        setModalError(`Já existe Pessoa cadastrada com este documento (${conflict.name}).`);
        return;
      }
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
      subtitle="O nome do Contato sincroniza 1:1 com o Nome de Perfil da Pessoa."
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
            disabled={submitting || !editName.trim()}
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
            className="rounded-md border border-destructive/20 bg-destructive/10 p-2 text-xs text-destructive"
          >
            {modalError}
          </div>
        ) : null}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Nome do Contato (Nome de Perfil) *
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

        {/* Bloco único inteligente de Vínculo com Pessoa (/pes) */}
        <div className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-3">
          <div>
            <div className="text-xs font-semibold text-foreground">
              Vínculo com Pessoa (/pes)
            </div>
            <p className="text-[11px] text-muted-foreground">
              Busque por nome, perfil, código ou CPF/CNPJ. Contatos sem vínculo permanecem apenas no Conversa.
            </p>
          </div>

          {selectedExistingPerson && !inlineCreateOpen ? (
            <div
              data-testid="linked-person-card"
              className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-primary/30 bg-background px-3 py-2.5"
            >
              <div className="min-w-0 space-y-0.5">
                <div className="text-xs font-semibold text-foreground truncate">
                  {selectedExistingPerson.code ? `#${selectedExistingPerson.code} — ` : ""}
                  {selectedExistingPerson.name}
                  {selectedExistingPerson.doc_num
                    ? ` · ${formatCpfCnpj(selectedExistingPerson.doc_num)}`
                    : ""}
                </div>
                <div className="text-[11px] text-muted-foreground">
                  Segunda linha exibida:{" "}
                  <strong className="text-foreground">{selectedExistingPerson.name}</strong>
                  {selectedExistingPerson.code ? ` (#${selectedExistingPerson.code})` : ""}
                </div>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setSelectedPersonId(null)}
                title="Desvincular Pessoa deste Contato"
                className="h-8 px-2.5 text-xs gap-1 shrink-0"
              >
                <IconLinkOff size={14} />
                <span>Desvincular</span>
              </Button>
            </div>
          ) : null}

          <ClearableInput
            aria-label="Buscar Pessoa por nome, perfil, código ou CPF/CNPJ"
            placeholder={
              loadingPersons
                ? "Carregando Pessoas..."
                : "Buscar por nome, perfil, código ou CPF/CNPJ..."
            }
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

          {isNewValidDoc && !inlineCreateOpen ? (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-primary/30 bg-primary/5 px-3 py-2 text-xs">
              <span className="text-foreground">
                Documento válido ({formatCpfCnpj(searchDigits)}) ainda não cadastrado.
              </span>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={handleOpenInlineCreateFromSearch}
                className="h-7 px-2.5 text-xs gap-1"
              >
                <IconPlus size={13} />
                <span>Cadastrar nova Pessoa com este CPF/CNPJ</span>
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
                  Cadastro rápido de Pessoa (vínculo automático)
                </span>
                <div className="flex items-center gap-2">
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
                    Fechar cadastro rápido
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
                  Nome Completo / Razão Social da Nova Pessoa *
                </label>
                <ClearableInput
                  placeholder="Ex: Maria Aparecida Souza ou Empresa S.A."
                  value={quickPersonName}
                  onChange={(e) => setQuickPersonName(e.target.value)}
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
                    onChange={(v) =>
                      setQuickPersonType((v as "PF" | "PJ" | "ND") || "PF")
                    }
                    placeholder="Tipo"
                  />
                </div>
              </div>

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
            </div>
          ) : (
            <div className="max-h-44 overflow-y-auto divide-y divide-border rounded-md border border-border bg-background">
              {filteredCatalog.length === 0 ? (
                <div className="px-3 py-2.5 text-xs text-muted-foreground">
                  {loadingPersons
                    ? "Carregando catálogo..."
                    : isNewValidDoc
                      ? "Nenhuma Pessoa encontrada. Use o botão acima para cadastrar."
                      : "Nenhuma Pessoa encontrada para a busca."}
                </div>
              ) : (
                filteredCatalog.map((p) => {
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
        </div>
      </form>
    </Modal>
  );
};
