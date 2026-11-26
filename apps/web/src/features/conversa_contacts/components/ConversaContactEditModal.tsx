import React, { useCallback, useEffect, useMemo, useState } from "react";
import { IconAddressBook, IconLinkOff } from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { formatCpfCnpj, onlyDigits } from "@/features/pessoas_todas/pessoasApi";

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

const PERSON_TYPE_OPTIONS: SearchableOption[] = [
  { value: "PF", label: "Pessoa Física (PF)" },
  { value: "PJ", label: "Pessoa Jurídica (PJ)" },
  { value: "ND", label: "Não Definido (ND)" },
];

const UNLINKED_OPTION_VALUE = "__unlinked__";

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
  const [personLinkMode, setPersonLinkMode] = useState<"existing" | "create_new">("existing");
  const [selectedPersonId, setSelectedPersonId] = useState<string>(UNLINKED_OPTION_VALUE);

  const [quickPersonName, setQuickPersonName] = useState("");
  const [quickPersonType, setQuickPersonType] = useState<"PF" | "PJ" | "ND">("PF");
  const [quickPersonDoc, setQuickPersonDoc] = useState("");
  const [quickPersonEmail, setQuickPersonEmail] = useState("");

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
      setPersonsCatalog(res.data);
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
    setPersonLinkMode("existing");
    setSelectedPersonId(contact.person_id || UNLINKED_OPTION_VALUE);
    setQuickPersonName(isRawPhoneOrPlaceholderName(contact.name) ? "" : contact.name);
    setQuickPersonType("PF");
    setQuickPersonDoc("");
    setQuickPersonEmail("");
    void loadPersonsCatalog();
  }, [open, contact, loadPersonsCatalog]);

  const personOptions = useMemo<SearchableOption[]>(() => {
    const base: SearchableOption[] = [
      {
        value: UNLINKED_OPTION_VALUE,
        label: "Sem vínculo com Pessoa (apenas Contato no Conversa)",
      },
    ];
    for (const p of personsCatalog) {
      const docPart = p.doc_num ? ` · ${formatCpfCnpj(p.doc_num)}` : "";
      base.push({
        value: p.id,
        label: `#${p.code} — ${p.name}${docPart}`,
      });
    }
    return base;
  }, [personsCatalog]);

  const selectedExistingPerson = useMemo(() => {
    if (selectedPersonId === UNLINKED_OPTION_VALUE) return null;
    return personsCatalog.find((p) => p.id === selectedPersonId) || null;
  }, [personsCatalog, selectedPersonId]);

  const handleSelectExistingPerson = (val: string) => {
    const nextVal = val || UNLINKED_OPTION_VALUE;
    setSelectedPersonId(nextVal);
    if (nextVal !== UNLINKED_OPTION_VALUE) {
      const matched = personsCatalog.find((p) => p.id === nextVal);
      if (matched && isRawPhoneOrPlaceholderName(editName)) {
        setEditName((matched.profile_name || matched.name).trim());
      }
    }
  };

  const handleQuickDocChange = (raw: string) => {
    const digits = onlyDigits(raw).slice(0, 14);
    setQuickPersonDoc(
      digits.length === 11 || digits.length === 14 ? formatCpfCnpj(digits) : raw
    );
    if (digits.length === 11) setQuickPersonType("PF");
    else if (digits.length === 14) setQuickPersonType("PJ");
    else if (digits.length === 0) setQuickPersonType("ND");
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !contact || !editName.trim()) return;
    if (personLinkMode === "create_new" && !quickPersonName.trim()) {
      setModalError("Informe o Nome Completo ou Razão Social da nova Pessoa.");
      return;
    }

    setSubmitting(true);
    setModalError(null);
    try {
      const payload: Record<string, unknown> = {
        name: editName.trim(),
        phone: editPhone.trim() || null,
      };

      if (personLinkMode === "create_new") {
        payload.create_person = {
          name: quickPersonName.trim(),
          person_type: quickPersonType,
          doc_num: onlyDigits(quickPersonDoc) || null,
          email: quickPersonEmail.trim() || null,
        };
      } else {
        payload.person_id =
          selectedPersonId === UNLINKED_OPTION_VALUE ? null : selectedPersonId;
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
          <div className="rounded-md border border-destructive/20 bg-destructive/10 p-2 text-xs text-destructive">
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

        {/* Seção: Vínculo 1:1 com o App Pessoas */}
        <div className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-xs font-semibold text-foreground">
                Vínculo com Pessoa (/pes)
              </div>
              <p className="text-[11px] text-muted-foreground">
                Opcional. Ativa o papel Contato na Pessoa e exibe a Razão Social/Nome abaixo do perfil.
              </p>
            </div>

            <div
              role="tablist"
              aria-label="Modo de vínculo com Pessoa"
              className="inline-flex items-center gap-1 rounded-md border border-border bg-background p-0.5"
            >
              <button
                type="button"
                role="tab"
                aria-selected={personLinkMode === "existing"}
                onClick={() => setPersonLinkMode("existing")}
                className={`rounded px-2 py-1 text-[11px] font-semibold transition-colors ${
                  personLinkMode === "existing"
                    ? "bg-primary/10 text-primary"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Selecionar Existente
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={personLinkMode === "create_new"}
                onClick={() => setPersonLinkMode("create_new")}
                className={`rounded px-2 py-1 text-[11px] font-semibold transition-colors ${
                  personLinkMode === "create_new"
                    ? "bg-primary/10 text-primary"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                + Criar Nova Pessoa
              </button>
            </div>
          </div>

          {personLinkMode === "existing" ? (
            <div className="space-y-2">
              <div className="flex items-center gap-2">
                <div className="flex-1 min-w-0">
                  <SearchableSelect
                    options={personOptions}
                    value={selectedPersonId}
                    onChange={handleSelectExistingPerson}
                    placeholder={
                      loadingPersons
                        ? "Carregando Pessoas..."
                        : "Pesquisar Pessoa por nome, código ou CPF/CNPJ..."
                    }
                  />
                </div>
                {selectedPersonId !== UNLINKED_OPTION_VALUE ? (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setSelectedPersonId(UNLINKED_OPTION_VALUE)}
                    title="Desvincular Pessoa deste Contato"
                    className="h-9 px-2.5 text-xs gap-1 shrink-0"
                  >
                    <IconLinkOff size={14} />
                    <span>Desvincular</span>
                  </Button>
                ) : null}
              </div>

              {selectedExistingPerson ? (
                <div className="rounded-md border border-border bg-background px-3 py-2 text-[11px] text-muted-foreground">
                  Segunda linha exibida:{" "}
                  <strong className="text-foreground">
                    {selectedExistingPerson.name}
                  </strong>{" "}
                  (#{selectedExistingPerson.code})
                </div>
              ) : null}
            </div>
          ) : (
            <div className="space-y-2.5 pt-0.5">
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
                    CPF / CNPJ (Opcional)
                  </label>
                  <ClearableInput
                    placeholder="CPF ou CNPJ"
                    value={quickPersonDoc}
                    onChange={(e) => handleQuickDocChange(e.target.value)}
                    onClear={() => handleQuickDocChange("")}
                  />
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
          )}
        </div>
      </form>
    </Modal>
  );
};
