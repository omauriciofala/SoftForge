import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconAddressBook,
  IconBrandFacebook,
  IconBrandInstagram,
  IconBrandWhatsapp,
  IconEdit,
  IconExternalLink,
  IconHistory,
  IconLink,
  IconLinkOff,
  IconMessageCircle,
  IconRefresh,
  IconTrash,
  IconUsers,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { parseAppRouteSegments } from "@/features/registry";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ContactAvatar } from "@/components/ui/contact-avatar";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/listing-filters";
import { ListingHeader } from "@/components/ui/listing-header";
import { Modal } from "@/components/ui/modal";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { formatCpfCnpj, onlyDigits } from "@/features/pessoas_todas/pessoasApi";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ContactHistoryPage } from "./ContactHistoryPage";

export { FEATURE_META } from "./meta";

export interface ConversaContactItem {
  id: string;
  workspace_id: string;
  name: string;
  name_source: string;
  phone?: string | null;
  wa_identity: string;
  channel: string;
  source: string;
  ficha: Record<string, string>;
  notes?: string | null;
  avatar_url?: string | null;
  person_id?: string | null;
  person_name?: string | null;
  person_code?: number | null;
  person_doc_num?: string | null;
  created_at: string;
}

interface PersonLookupItem {
  id: string;
  code: number;
  name: string;
  profile_name: string | null;
  doc_num: string | null;
  person_type: "PF" | "PJ" | "ND";
}

function isRawPhoneOrPlaceholderName(raw: string): boolean {
  const clean = (raw || "").trim();
  if (!clean || clean === "~" || clean === "-" || clean === "Contato") {
    return true;
  }
  const stripped = clean.replace(/@(s\.whatsapp\.net|lid|c\.us)$/i, "");
  return !/[a-zA-ZÀ-ÿ]/.test(stripped);
}

function renderContactChannelIcon(channel: string) {
  if (channel === "instagram") {
    return <IconBrandInstagram className="h-3 w-3 text-pink-600 shrink-0" />;
  }
  if (channel === "messenger") {
    return <IconBrandFacebook className="h-3 w-3 text-blue-600 shrink-0" />;
  }
  return <IconBrandWhatsapp className="h-3 w-3 text-emerald-600 shrink-0" />;
}

const CHANNEL_OPTIONS: SearchableOption[] = [
  { value: "all", label: "Todos os canais" },
  { value: "whatsapp", label: "WhatsApp (QR Code / API Hub)" },
  { value: "whatsapp_cloud", label: "WhatsApp Cloud API (Oficial)" },
  { value: "instagram", label: "Instagram Direct" },
  { value: "messenger", label: "Facebook Messenger" },
];

const CREATE_CHANNEL_OPTIONS: SearchableOption[] = [
  { value: "whatsapp", label: "WhatsApp (QR Code / API Hub)" },
  { value: "whatsapp_cloud", label: "WhatsApp Cloud API (Oficial)" },
  { value: "instagram", label: "Instagram Direct" },
  { value: "messenger", label: "Facebook Messenger" },
];

const PERSON_TYPE_OPTIONS: SearchableOption[] = [
  { value: "PF", label: "Pessoa Física (PF)" },
  { value: "PJ", label: "Pessoa Jurídica (PJ)" },
  { value: "ND", label: "Não Definido (ND)" },
];

const UNLINKED_OPTION_VALUE = "__unlinked__";

export const ConversaContactsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { navigate, segments } = useRouter();

  const historyContactId = useMemo(() => {
    const parsed = parseAppRouteSegments(segments || []);
    if (
      parsed.restSegments.length >= 2 &&
      parsed.restSegments[1]?.toLowerCase() === "historico"
    ) {
      return parsed.restSegments[0];
    }
    return null;
  }, [segments]);

  const workspaceId = activeWorkspace?.id;

  const [contacts, setContacts] = useState<ConversaContactItem[]>([]);
  const [loading, setLoading] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [channelFilter, setChannelFilter] = useState("all");

  // Create contact modal
  const [showCreateModal, setShowCreateModal] = useState(false);
  const [newName, setNewName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newWaIdentity, setNewWaIdentity] = useState("");
  const [newChannel, setNewChannel] = useState("whatsapp");
  const [submitting, setSubmitting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  // Unified Edit & Link to Person modal
  const [editingContact, setEditingContact] = useState<ConversaContactItem | null>(null);
  const [editName, setEditName] = useState("");
  const [editPhone, setEditPhone] = useState("");
  const [personLinkMode, setPersonLinkMode] = useState<"existing" | "create_new">("existing");
  const [selectedPersonId, setSelectedPersonId] = useState<string>(UNLINKED_OPTION_VALUE);

  // Quick-create new Person fields
  const [quickPersonName, setQuickPersonName] = useState("");
  const [quickPersonType, setQuickPersonType] = useState<"PF" | "PJ" | "ND">("PF");
  const [quickPersonDoc, setQuickPersonDoc] = useState("");
  const [quickPersonEmail, setQuickPersonEmail] = useState("");

  // Persons directory cache (lazy-loaded on first Edit/Link modal open)
  const [personsCatalog, setPersonsCatalog] = useState<PersonLookupItem[]>([]);
  const [loadingPersons, setLoadingPersons] = useState(false);

  const fetchContacts = useCallback(async () => {
    if (!workspaceId) return;
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (channelFilter !== "all") params.set("channel", channelFilter);
      if (searchQuery.trim()) params.set("q", searchQuery.trim());
      const res = await AXIOS_INSTANCE.get<ConversaContactItem[]>(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts?${params.toString()}`
      );
      setContacts(res.data);
    } catch (err) {
      console.error("Erro ao carregar contatos:", err);
    } finally {
      setLoading(false);
    }
  }, [workspaceId, channelFilter, searchQuery]);

  useEffect(() => {
    fetchContacts();
  }, [fetchContacts]);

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

  const handleCreateContact = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !newName.trim()) return;
    setSubmitting(true);
    setModalError(null);
    try {
      const identity =
        newWaIdentity.trim() || newPhone.trim() || `manual_${Date.now()}`;
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts`,
        {
          name: newName.trim(),
          name_source: "manual",
          wa_identity: identity,
          phone: newPhone.trim() || undefined,
          channel: newChannel,
          source: "organico",
        }
      );
      setShowCreateModal(false);
      setNewName("");
      setNewPhone("");
      setNewWaIdentity("");
      await fetchContacts();
    } catch (err: any) {
      setModalError(
        err?.response?.data?.message || "Não foi possível cadastrar o contato."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleStartEdit = (contact: ConversaContactItem) => {
    setModalError(null);
    setEditingContact(contact);
    setEditName(contact.name);
    setEditPhone(contact.phone || "");
    setPersonLinkMode("existing");
    setSelectedPersonId(contact.person_id || UNLINKED_OPTION_VALUE);
    setQuickPersonName(
      isRawPhoneOrPlaceholderName(contact.name) ? "" : contact.name
    );
    setQuickPersonType("PF");
    setQuickPersonDoc("");
    setQuickPersonEmail("");
    void loadPersonsCatalog();
  };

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
    setQuickPersonDoc(digits.length === 11 || digits.length === 14 ? formatCpfCnpj(digits) : raw);
    if (digits.length === 11) setQuickPersonType("PF");
    else if (digits.length === 14) setQuickPersonType("PJ");
    else if (digits.length === 0) setQuickPersonType("ND");
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!workspaceId || !editingContact || !editName.trim()) return;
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

      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts/${editingContact.id}`,
        payload
      );
      setEditingContact(null);
      await fetchContacts();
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

  const handleOpenConversation = async (contact: ConversaContactItem) => {
    if (!workspaceId) return;
    try {
      const res = await AXIOS_INSTANCE.post<{ id: string }>(
        `/api/v1/workspaces/${workspaceId}/conversa/threads`,
        {
          contact_id: contact.id,
          channel: contact.channel,
        }
      );
      navigate(`/crm/inbox?thread=${res.data.id}`);
    } catch (err) {
      console.error("Erro ao abrir conversa para o contato:", err);
    }
  };

  const handleDeleteContact = async (contactId: string) => {
    if (!workspaceId) return;
    if (!window.confirm("Tem certeza que deseja excluir este contato?")) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts/${contactId}`
      );
      await fetchContacts();
    } catch (err) {
      console.error("Erro ao excluir contato:", err);
    }
  };

  const handleEnrichContactBrasilApi = async (contactId: string) => {
    if (!workspaceId) return;
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${workspaceId}/conversa/contacts/${contactId}/enrich-brasilapi`,
        { enrich_ddd: true }
      );
      await fetchContacts();
    } catch (err) {
      console.error("Erro ao enriquecer contato via BrasilAPI:", err);
    }
  };

  if (!activeWorkspace) {
    return (
      <div className="p-8 text-center text-sm text-muted-foreground">
        Selecione um workspace para gerenciar os Contatos.
      </div>
    );
  }

  if (historyContactId) {
    return (
      <ContactHistoryPage
        workspaceId={activeWorkspace.id}
        contactId={historyContactId}
        onBack={() => navigate("/crm/contatos")}
        onOpenActiveThread={(threadId) => navigate(`/crm/inbox?thread=${threadId}`)}
      />
    );
  }

  const selectedExistingPerson =
    selectedPersonId !== UNLINKED_OPTION_VALUE
      ? personsCatalog.find((p) => p.id === selectedPersonId) || null
      : null;

  return (
    <div className="space-y-4">
      <ListingHeader
        title="Contatos Omnichannel"
        subtitle="Contatos do Conversa com vínculo opcional 1:1 ao App Pessoas."
        primaryActionLabel="Novo Contato"
        onPrimaryAction={() => {
          setModalError(null);
          setShowCreateModal(true);
        }}
        actions={
          <Button
            variant="outline"
            size="sm"
            onClick={fetchContacts}
            disabled={loading}
            className="h-8 text-xs gap-1.5"
          >
            <IconRefresh className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Atualizar</span>
          </Button>
        }
      />

      <ListingFilters
        search={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Buscar por nome, Pessoa vinculada, CPF/CNPJ ou telefone..."
        tableKey="conversa-contacts-grid"
        rightSlot={
          <div className="w-full sm:w-56">
            <SearchableSelect
              options={CHANNEL_OPTIONS}
              value={channelFilter}
              onChange={setChannelFilter}
              placeholder="Filtrar canal"
            />
          </div>
        }
      />

      <DataTableCard tableKey="conversa-contacts-grid">
        {loading && contacts.length === 0 ? (
          <div className="py-12 text-center text-xs text-muted-foreground">
            Carregando contatos...
          </div>
        ) : contacts.length === 0 ? (
          <EmptyState
            icon={<IconUsers className="h-5 w-5" />}
            title="Nenhum contato encontrado"
            description="Cadastre um contato manualmente ou receba mensagens na Caixa de Entrada."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3 font-semibold">Contato</th>
                  <th className="px-4 py-3 font-semibold">Origem do Nome</th>
                  <th className="px-4 py-3 font-semibold">Telefone / WA Identity</th>
                  <th className="px-4 py-3 font-semibold">Canal</th>
                  <th className="px-4 py-3 font-semibold">Ficha (JSONB)</th>
                  <th className="px-4 py-3 text-right font-semibold">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {contacts.map((c) => {
                  const fichaCount = Object.keys(c.ficha || {}).length;
                  return (
                    <tr key={c.id} className="hover:bg-muted/30 transition-colors">
                      <td className="px-4 py-3 font-medium text-foreground">
                        <div className="flex items-center gap-3 min-w-0">
                          <div className="relative shrink-0">
                            <ContactAvatar
                              workspaceId={activeWorkspace.id}
                              name={c.name}
                              seed={c.phone || c.wa_identity || c.id}
                              avatarTarget={c.phone || c.wa_identity}
                              avatarUrl={c.avatar_url}
                              size="md"
                              shape="circle"
                            />
                            <div className="absolute -bottom-0.5 -right-0.5 h-4 w-4 rounded-full bg-card border border-border flex items-center justify-center shadow-2xs">
                              {renderContactChannelIcon(c.channel)}
                            </div>
                          </div>
                          <div className="min-w-0">
                            <div className="font-semibold text-foreground truncate">
                              {c.name}
                            </div>
                            {c.person_name ? (
                              <div className="text-[11px] text-muted-foreground truncate max-w-xs">
                                {c.person_name}
                              </div>
                            ) : null}
                            {c.notes ? (
                              <div className="text-[10px] text-muted-foreground/80 truncate max-w-xs">
                                {c.notes}
                              </div>
                            ) : null}
                          </div>
                        </div>
                      </td>
                      <td className="px-4 py-3 font-mono text-[11px] text-muted-foreground">
                        {c.name_source === "manual"
                          ? "manual (protegido)"
                          : c.name_source}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        <div>{c.phone || "—"}</div>
                        {c.wa_identity ? (
                          <div className="font-mono text-[10px] opacity-75">
                            {c.wa_identity}
                          </div>
                        ) : null}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        {c.channel}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        <div>
                          {fichaCount > 0 ? `${fichaCount} atributo(s)` : "Vazia"}
                        </div>
                        {c.ficha?.uf || c.ficha?.razao_social ? (
                          <div className="text-[10px] font-mono text-primary truncate max-w-[180px]">
                            {[
                              c.ficha?.uf
                                ? `${c.ficha.uf} (DDD ${c.ficha.ddd || ""})`
                                : null,
                              c.ficha?.razao_social,
                            ]
                              .filter(Boolean)
                              .join(" • ")}
                          </div>
                        ) : null}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <ActionMenu align="right" title={`Ações de ${c.name}`}>
                          <ActionMenuItem
                            icon={<IconMessageCircle size={14} />}
                            label="Abrir Conversa 1:1"
                            onClick={() => handleOpenConversation(c)}
                          />
                          <ActionMenuItem
                            icon={<IconHistory size={14} />}
                            label="Histórico"
                            onClick={() => navigate(`/crm/contatos/${c.id}/historico`)}
                          />
                          <ActionMenuItem
                            icon={<IconEdit size={14} />}
                            label="Editar Contato"
                            onClick={() => handleStartEdit(c)}
                          />
                          <ActionMenuItem
                            icon={<IconLink size={14} />}
                            label="Vincular a Pessoa"
                            onClick={() => handleStartEdit(c)}
                          />
                          {c.person_id ? (
                            <ActionMenuItem
                              icon={<IconExternalLink size={14} />}
                              label="Ver em Pessoas"
                              onClick={() => navigate("/pes/contatos")}
                            />
                          ) : null}
                          <ActionMenuItem
                            icon={<IconRefresh size={14} />}
                            label="Detectar UF/DDD (BrasilAPI)"
                            onClick={() => handleEnrichContactBrasilApi(c.id)}
                          />
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTrash size={14} />}
                            label="Excluir Contato"
                            variant="danger"
                            onClick={() => handleDeleteContact(c.id)}
                          />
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

      {/* Modal: Novo Contato Manual */}
      <Modal
        open={showCreateModal}
        onClose={() => {
          setModalError(null);
          setShowCreateModal(false);
        }}
        size="md"
        icon={<IconUsers size={18} />}
        title="Novo Contato Omnichannel"
        subtitle="Cadastro manual protegido contra sobrescrita de push_name."
        footer={
          <div className="flex w-full items-center justify-end gap-2">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setModalError(null);
                setShowCreateModal(false);
              }}
            >
              Cancelar
            </Button>
            <Button
              type="submit"
              form="create-conversa-contact-form"
              size="sm"
              disabled={submitting || !newName.trim()}
            >
              {submitting ? "Salvando..." : "Salvar"}
            </Button>
          </div>
        }
      >
        <form
          id="create-conversa-contact-form"
          onSubmit={handleCreateContact}
          className="space-y-3"
        >
          {modalError ? (
            <div className="rounded-md border border-destructive/20 bg-destructive/10 p-2 text-xs text-destructive">
              {modalError}
            </div>
          ) : null}
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Nome do Contato *
            </label>
            <ClearableInput
              placeholder="Ex: João Silva"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              onClear={() => setNewName("")}
              required
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Telefone (Opcional)
            </label>
            <ClearableInput
              placeholder="Ex: 5511999998888"
              value={newPhone}
              onChange={(e) => setNewPhone(e.target.value)}
              onClear={() => setNewPhone("")}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              WA Identity / @lid (Opcional)
            </label>
            <ClearableInput
              placeholder="Preenchido automaticamente se omitido"
              value={newWaIdentity}
              onChange={(e) => setNewWaIdentity(e.target.value)}
              onClear={() => setNewWaIdentity("")}
            />
          </div>
          <div className="space-y-1">
            <label className="text-xs font-normal text-muted-foreground">
              Canal
            </label>
            <SearchableSelect
              options={CREATE_CHANNEL_OPTIONS}
              value={newChannel}
              onChange={setNewChannel}
              placeholder="Canal"
            />
          </div>
        </form>
      </Modal>

      {/* Modal Unificado: Editar Contato & Vincular a Pessoa */}
      <Modal
        open={Boolean(editingContact)}
        onClose={() => {
          setModalError(null);
          setEditingContact(null);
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
                setEditingContact(null);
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
    </div>
  );
};

export default ConversaContactsView;
