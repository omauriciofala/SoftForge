import React, { useEffect, useMemo, useRef, useState } from "react";
import { IconLinkOff, IconUserPlus } from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { type ConversaContactItem } from "@/features/conversa_contacts/components/ConversaContactEditModal";
import {
  buildPhoneLookupAliases,
  type DetectedMessageContact,
  toCanonicalWaDigits,
} from "@/features/conversa_inbox/components/chatContactCards";
import {
  formatCpfCnpj,
  onlyDigits,
  type PessoasPerson,
} from "@/features/pessoas_todas/pessoasApi";

const UNLINKED_OPTION_VALUE = "__unlinked__";

const PERSON_TYPE_OPTIONS: SearchableOption[] = [
  { value: "PF", label: "Pessoa Física (PF)" },
  { value: "PJ", label: "Pessoa Jurídica (PJ)" },
  { value: "ND", label: "Não Definido (ND)" },
];

export interface ChatInsertContactModalProps {
  open: boolean;
  workspaceId?: string;
  defaultChannel?: string;
  draft: DetectedMessageContact | null;
  existingPersons?: PessoasPerson[];
  onClose: () => void;
  onSaved: (contact: ConversaContactItem) => void | Promise<void>;
}

/**
 * Modal pré-preenchido para cadastrar um contato detectado em mensagem
 * (`/crm/inbox` ou `/crm/grupos`) em `/crm/contatos` com vínculo opcional à Pessoa (`/pes`).
 */
export const ChatInsertContactModal: React.FC<ChatInsertContactModalProps> = ({
  open,
  workspaceId,
  defaultChannel = "whatsapp",
  draft,
  existingPersons,
  onClose,
  onSaved,
}) => {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [personLinkMode, setPersonLinkMode] = useState<"existing" | "create_new">("existing");
  const [selectedPersonId, setSelectedPersonId] = useState<string>(UNLINKED_OPTION_VALUE);

  const [quickPersonName, setQuickPersonName] = useState("");
  const [quickPersonType, setQuickPersonType] = useState<"PF" | "PJ" | "ND">("PF");
  const [quickPersonDoc, setQuickPersonDoc] = useState("");
  const [quickPersonEmail, setQuickPersonEmail] = useState("");

  const [personsCatalog, setPersonsCatalog] = useState<PessoasPerson[]>([]);
  const [loadingPersons, setLoadingPersons] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);
  const nameInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open || !draft) return;
    setModalError(null);
    setName(draft.extractedName || "");
    setPhone(draft.formattedPhone || draft.rawPhone || "");
    setPersonLinkMode("existing");
    setSelectedPersonId(UNLINKED_OPTION_VALUE);
    setQuickPersonName(draft.extractedName || "");
    setQuickPersonType("PF");
    setQuickPersonDoc("");
    setQuickPersonEmail("");

    if (!draft.extractedName) {
      window.setTimeout(() => {
        nameInputRef.current?.focus();
      }, 30);
    }

    if (existingPersons) {
      setPersonsCatalog(existingPersons.filter((p) => p && !p.is_trashed));
      return;
    }

    if (!workspaceId) return;
    let cancelled = false;
    setLoadingPersons(true);
    AXIOS_INSTANCE.get<PessoasPerson[]>(
      `/api/v1/workspaces/${workspaceId}/pessoas/list`
    )
      .then((res) => {
        if (!cancelled) {
          setPersonsCatalog(
            (Array.isArray(res.data) ? res.data : []).filter((p) => p && !p.is_trashed)
          );
        }
      })
      .catch(() => {
        if (!cancelled) setPersonsCatalog([]);
      })
      .finally(() => {
        if (!cancelled) setLoadingPersons(false);
      });

    return () => {
      cancelled = true;
    };
  }, [open, draft, workspaceId, existingPersons]);

  const personOptions = useMemo<SearchableOption[]>(() => {
    const base: SearchableOption[] = [
      {
        value: UNLINKED_OPTION_VALUE,
        label: "Sem vínculo com Pessoa (apenas Contato no Conversa)",
      },
    ];
    for (const p of personsCatalog) {
      if (p.is_trashed) continue;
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
    if (nextVal !== UNLINKED_OPTION_VALUE && !name.trim()) {
      const matched = personsCatalog.find((p) => p.id === nextVal);
      if (matched) {
        setName((matched.profile_name || matched.name).trim());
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

  const handleNameChange = (value: string) => {
    setName(value);
    if (personLinkMode === "create_new" && (!quickPersonName.trim() || quickPersonName === name)) {
      setQuickPersonName(value);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !draft) return;

    const cleanName = name.trim();
    const waDigits = toCanonicalWaDigits(phone || draft.rawPhone || draft.phoneKey);
    if (!cleanName) {
      setModalError("Informe o Nome do Contato.");
      return;
    }
    if (waDigits.length < 8) {
      setModalError("Informe um Telefone válido.");
      return;
    }
    if (personLinkMode === "create_new" && !quickPersonName.trim()) {
      setModalError("Informe o Nome Completo ou Razão Social da nova Pessoa.");
      return;
    }

    setSubmitting(true);
    setModalError(null);
    try {
      let savedContact: ConversaContactItem | null = null;
      try {
        const createRes = await AXIOS_INSTANCE.post<ConversaContactItem>(
          `/api/v1/workspaces/${workspaceId}/conversa/contacts`,
          {
            channel: defaultChannel,
            wa_identity: waDigits,
            phone: waDigits,
            name: cleanName,
            name_source: "manual",
            source: "organico",
          }
        );
        savedContact = createRes.data;
      } catch (createErr: unknown) {
        const errResp = (
          createErr as {
            response?: { status?: number; data?: { code?: string; message?: string; detail?: string } };
          }
        )?.response;
        const alreadyExists =
          errResp?.status === 400 ||
          errResp?.status === 409 ||
          errResp?.data?.code === "CONTACT_IDENTITY_EXISTS";
        if (!alreadyExists) {
          throw createErr;
        }
        const lookupRes = await AXIOS_INSTANCE.get<ConversaContactItem[]>(
          `/api/v1/workspaces/${workspaceId}/conversa/contacts?q=${encodeURIComponent(waDigits)}`
        );
        const aliases = new Set(buildPhoneLookupAliases(waDigits, true));
        savedContact =
          (Array.isArray(lookupRes.data) ? lookupRes.data : []).find((c) =>
            buildPhoneLookupAliases(c.phone || c.wa_identity, true).some((a) => aliases.has(a))
          ) || null;
        if (!savedContact) {
          throw createErr;
        }
      }

      if (
        personLinkMode === "create_new" ||
        (personLinkMode === "existing" && selectedPersonId !== UNLINKED_OPTION_VALUE)
      ) {
        const patchPayload: Record<string, unknown> = {
          name: cleanName,
          phone: waDigits,
        };
        if (personLinkMode === "create_new") {
          patchPayload.create_person = {
            name: quickPersonName.trim(),
            person_type: quickPersonType,
            doc_num: onlyDigits(quickPersonDoc) || null,
            email: quickPersonEmail.trim() || null,
          };
        } else {
          patchPayload.person_id = selectedPersonId;
        }
        const patchRes = await AXIOS_INSTANCE.patch<ConversaContactItem>(
          `/api/v1/workspaces/${workspaceId}/conversa/contacts/${savedContact.id}`,
          patchPayload
        );
        savedContact = patchRes.data;
      }

      await onSaved(savedContact);
    } catch (err: unknown) {
      const resp = (
        err as {
          response?: { data?: { message?: string; detail?: string; error?: { message?: string } } };
        }
      )?.response?.data;
      setModalError(
        resp?.error?.message ||
          resp?.message ||
          resp?.detail ||
          "Não foi possível cadastrar o contato."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      open={open && Boolean(draft)}
      onClose={() => {
        setModalError(null);
        onClose();
      }}
      size="md"
      icon={<IconUserPlus size={18} />}
      title="Inserir Contato na Base"
      subtitle="Salva em Contatos do Conversa (/crm/contatos) com vínculo opcional à Pessoa (/pes)."
      footer={
        <div className="flex w-full items-center justify-end gap-2">
          <Button
            type="button"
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
            form="chat-insert-contact-form"
            size="sm"
            data-testid="chat-insert-contact-submit-btn"
            disabled={submitting || !name.trim() || !phone.trim()}
          >
            {submitting ? "Salvando..." : "Salvar"}
          </Button>
        </div>
      }
    >
      <form
        id="chat-insert-contact-form"
        onSubmit={handleSubmit}
        className="space-y-4"
      >
        {modalError ? (
          <div className="rounded-md border border-destructive/20 bg-destructive/10 p-2 text-xs text-destructive">
            {modalError}
          </div>
        ) : null}

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="space-y-1">
            <label
              htmlFor="chat-insert-contact-name"
              className="text-xs font-normal text-muted-foreground"
            >
              Nome do Contato (Nome de Perfil) *
            </label>
            <ClearableInput
              id="chat-insert-contact-name"
              ref={nameInputRef}
              placeholder="Ex.: Maria Oliveira"
              value={name}
              onChange={(e) => handleNameChange(e.target.value)}
              onClear={() => setName("")}
              required
            />
          </div>

          <div className="space-y-1">
            <label
              htmlFor="chat-insert-contact-phone"
              className="text-xs font-normal text-muted-foreground"
            >
              Telefone *
            </label>
            <ClearableInput
              id="chat-insert-contact-phone"
              placeholder="Ex.: 31 9 9988-7766"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              onClear={() => setPhone("")}
              required
            />
          </div>
        </div>

        {/* Seção opcional: Vínculo com Pessoa (/pes) */}
        <div className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <div className="text-xs font-semibold text-foreground">
                Vínculo com Pessoa (/pes)
              </div>
              <p className="text-[11px] text-muted-foreground">
                Opcional. Ativa o papel Contato na Pessoa e exibe a Razão Social/Nome no cartão.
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
                onClick={() => {
                  setPersonLinkMode("create_new");
                  if (!quickPersonName.trim() && name.trim()) {
                    setQuickPersonName(name.trim());
                  }
                }}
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
                    title="Desvincular Pessoa"
                    className="h-9 px-2.5 text-xs gap-1 shrink-0"
                  >
                    <IconLinkOff size={14} />
                    <span>Limpar</span>
                  </Button>
                ) : null}
              </div>

              {selectedExistingPerson ? (
                <div className="rounded-md border border-border bg-background px-3 py-2 text-[11px] text-muted-foreground">
                  Será vinculado a{" "}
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
                <label
                  htmlFor="chat-insert-person-name"
                  className="text-xs font-normal text-muted-foreground"
                >
                  Nome Completo / Razão Social da Nova Pessoa *
                </label>
                <ClearableInput
                  id="chat-insert-person-name"
                  placeholder="Ex.: Maria Aparecida Souza ou Empresa S.A."
                  value={quickPersonName}
                  onChange={(e) => setQuickPersonName(e.target.value)}
                  onClear={() => setQuickPersonName("")}
                />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div className="space-y-1">
                  <label
                    htmlFor="chat-insert-person-doc"
                    className="text-xs font-normal text-muted-foreground"
                  >
                    CPF / CNPJ (Opcional)
                  </label>
                  <ClearableInput
                    id="chat-insert-person-doc"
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
                <label
                  htmlFor="chat-insert-person-email"
                  className="text-xs font-normal text-muted-foreground"
                >
                  E-mail Principal (Opcional)
                </label>
                <ClearableInput
                  id="chat-insert-person-email"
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
