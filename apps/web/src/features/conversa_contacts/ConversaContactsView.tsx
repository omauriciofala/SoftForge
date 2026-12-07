import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBrandFacebook,
  IconBrandInstagram,
  IconBrandWhatsapp,
  IconEdit,
  IconExternalLink,
  IconHistory,
  IconLink,
  IconMessageCircle,
  IconRefresh,
  IconTrash,
  IconUsers,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useIsMobile } from "@/core/mobile/useIsMobile";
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
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import {
  ConversaContactEditModal,
  type ConversaContactItem,
} from "./components/ConversaContactEditModal";
import {
  ContactPersonLinkIcon,
  getContactPersonAvatarRingClass,
} from "@/features/conversa_inbox/components/ContactPersonLinkIndicator";
import { ContactHistoryPage } from "./ContactHistoryPage";
import { AutoCadastroInviteModal } from "@/features/pessoas_todas/components/AutoCadastroInviteModal";
import { PersonFormModal } from "@/features/pessoas_todas/components/PersonFormModal";

export { FEATURE_META } from "./meta";
export type { ConversaContactItem } from "./components/ConversaContactEditModal";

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

export const ConversaContactsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { navigate, segments } = useRouter();
  const isMobile = useIsMobile();

  const historyContactId = useMemo(() => {
    const parsed = parseAppRouteSegments(segments || []);
    if (
      parsed.restSegments.length >= 2 &&
      parsed.restSegments[1]?.toLowerCase() === "historico"
    ) {
      const raw = parsed.restSegments[0];
      try {
        return decodeURIComponent(raw);
      } catch {
        return raw;
      }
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
  const [editingPersonId, setEditingPersonId] = useState<string | null>(null);
  const [autoCadastroContact, setAutoCadastroContact] = useState<ConversaContactItem | null>(null);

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
    setEditingContact(contact);
  };

  const handleOpenConversation = async (contact: ConversaContactItem) => {
    if (!workspaceId) return;
    try {
      const res = await AXIOS_INSTANCE.post<{ id: string; code?: string }>(
        `/api/v1/workspaces/${workspaceId}/conversa/threads`,
        {
          contact_id: contact.id,
          channel: contact.channel,
        }
      );
      navigate(`/crm/inbox?thread=${encodeURIComponent(res.data.code || res.data.id)}`);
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
        onOpenActiveThread={(threadRef) =>
          navigate(`/crm/inbox?thread=${encodeURIComponent(threadRef)}`)
        }
      />
    );
  }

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
        searchPlaceholder="Buscar por nome, Pessoa, cidade, CPF/CNPJ ou telefone..."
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

      {isMobile ? (
        loading && contacts.length === 0 ? (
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
          <div data-testid="mobile-contacts-list" className="space-y-2.5">
            {contacts.map((c) => {
              const fichaCount = Object.keys(c.ficha || {}).length;
              return (
                <div
                  key={c.id}
                  className="rounded-xl border border-border bg-card p-3.5 space-y-3"
                >
                  <div className="flex items-start justify-between gap-2.5">
                    <button
                      type="button"
                      onClick={() => handleOpenConversation(c)}
                      className="flex items-center gap-3 min-w-0 flex-1 text-left"
                    >
                      <div className="relative shrink-0">
                        <ContactAvatar
                          workspaceId={activeWorkspace.id}
                          name={c.name}
                          seed={c.phone || c.wa_identity || c.id}
                          avatarTarget={c.phone || c.wa_identity}
                          avatarUrl={c.avatar_url}
                          size="md"
                          shape="circle"
                          className={getContactPersonAvatarRingClass({
                            personId: c.person_id,
                            personName: c.person_name,
                            organizationPersonId: c.organization_person_id,
                            organizationPersonName: c.organization_person_name,
                          })}
                        />
                        <div className="absolute -bottom-0.5 -right-0.5 h-4 w-4 rounded-full bg-card border border-border flex items-center justify-center shadow-2xs">
                          {renderContactChannelIcon(c.channel)}
                        </div>
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1 min-w-0">
                          <p className="text-sm font-semibold text-foreground truncate">{c.name}</p>
                          <ContactPersonLinkIcon
                            size={14}
                            personId={c.person_id}
                            personName={c.person_name}
                            organizationPersonId={c.organization_person_id}
                            organizationPersonName={c.organization_person_name}
                          />
                        </div>
                        <p className="text-xs font-mono text-muted-foreground truncate">
                          {c.phone || c.wa_identity || "Sem telefone/identidade"}
                        </p>
                        <p className="text-[11px] text-muted-foreground truncate">
                          {c.person_name
                            ? `Pessoa: ${c.person_name}${c.organization_person_name ? ` · Org: ${c.organization_person_name}` : ""}`
                            : c.organization_person_name
                              ? `Org: ${c.organization_person_name}`
                              : `${c.channel}${fichaCount > 0 ? ` • ${fichaCount} atributo(s)` : ""}`}
                        </p>
                        {c.ficha?.cidade ? (
                          <p className="text-[11px] text-muted-foreground/90 truncate">
                            Cidade:{" "}
                            {c.ficha.uf
                              ? `${String(c.ficha.cidade)} - ${String(c.ficha.uf)}`
                              : String(c.ficha.cidade)}
                          </p>
                        ) : null}
                      </div>
                    </button>
                    <ActionMenu align="right" title={`Ações de ${c.name}`}>
                      <ActionMenuItem
                        icon={<IconMessageCircle size={14} />}
                        label="Abrir Conversa 1:1"
                        onClick={() => handleOpenConversation(c)}
                      />
                      <ActionMenuItem
                        icon={<IconHistory size={14} />}
                        label="Histórico"
                        onClick={() =>
                          navigate(
                            `/crm/contatos/${encodeURIComponent(c.slug || c.id)}/historico`
                          )
                        }
                      />
                      <ActionMenuItem
                        icon={<IconEdit size={14} />}
                        label="Editar Contato"
                        onClick={() => handleStartEdit(c)}
                      />
                      <ActionMenuItem
                        icon={<IconLink size={14} />}
                        label="Link de Auto-Cadastro"
                        onClick={() => setAutoCadastroContact(c)}
                      />
                      {c.person_id ? (
                        <ActionMenuItem
                          icon={<IconExternalLink size={14} />}
                          label="Editar Pessoa"
                          onClick={() => setEditingPersonId(c.person_id!)}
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
                  </div>
                  <div className="flex items-center gap-2 pt-1 border-t border-border/60">
                    <Button
                      type="button"
                      size="sm"
                      className="flex-1 h-9 text-xs gap-1.5"
                      onClick={() => handleOpenConversation(c)}
                    >
                      <IconMessageCircle size={14} />
                      <span>Conversar</span>
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="h-9 px-3 text-xs gap-1"
                      onClick={() => handleStartEdit(c)}
                    >
                      <IconEdit size={14} />
                      <span>Editar</span>
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      className="h-9 px-3 text-xs gap-1"
                      onClick={() => setAutoCadastroContact(c)}
                    >
                      <IconLink size={14} />
                      <span>Link</span>
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        )
      ) : (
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
                              className={getContactPersonAvatarRingClass({
                                personId: c.person_id,
                                personName: c.person_name,
                                organizationPersonId: c.organization_person_id,
                                organizationPersonName: c.organization_person_name,
                              })}
                            />
                            <div className="absolute -bottom-0.5 -right-0.5 h-4 w-4 rounded-full bg-card border border-border flex items-center justify-center shadow-2xs">
                              {renderContactChannelIcon(c.channel)}
                            </div>
                          </div>
                          <div className="min-w-0">
                            <div className="flex items-center gap-1 min-w-0">
                              <span className="font-semibold text-foreground truncate">
                                {c.name}
                              </span>
                              <ContactPersonLinkIcon
                                size={14}
                                personId={c.person_id}
                                personName={c.person_name}
                                organizationPersonId={c.organization_person_id}
                                organizationPersonName={c.organization_person_name}
                              />
                            </div>
                            {c.person_name ? (
                              c.person_id ? (
                                <button
                                  type="button"
                                  onClick={() => setEditingPersonId(c.person_id!)}
                                  className="group inline-flex items-center gap-1 text-[11px] text-muted-foreground hover:text-primary hover:underline truncate max-w-xs cursor-pointer"
                                  title="Editar Pessoa vinculada"
                                >
                                  <span className="truncate">{c.person_name}</span>
                                  <IconExternalLink
                                    size={11}
                                    className="shrink-0 opacity-75 group-hover:opacity-100 transition-opacity"
                                  />
                                </button>
                              ) : (
                                <div className="text-[11px] text-muted-foreground truncate max-w-xs">
                                  {c.person_name}
                                </div>
                              )
                            ) : null}
                            {c.organization_person_name ? (
                              <div className="text-[11px] text-muted-foreground truncate max-w-xs">
                                Org: {c.organization_person_name}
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
                        {c.ficha?.cidade || c.ficha?.uf || c.ficha?.razao_social ? (
                          <div className="text-[10px] font-mono text-primary truncate max-w-[200px]">
                            {[
                              c.ficha?.cidade
                                ? c.ficha?.uf
                                  ? `${c.ficha.cidade} - ${c.ficha.uf}`
                                  : String(c.ficha.cidade)
                                : null,
                              c.ficha?.uf && !c.ficha?.cidade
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
                            onClick={() =>
                              navigate(`/crm/contatos/${encodeURIComponent(c.slug || c.id)}/historico`)
                            }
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
                          <ActionMenuItem
                            icon={<IconLink size={14} />}
                            label="Link de Auto-Cadastro"
                            onClick={() => setAutoCadastroContact(c)}
                          />
                          {c.person_id ? (
                            <ActionMenuItem
                              icon={<IconExternalLink size={14} />}
                              label="Editar Pessoa"
                              onClick={() => setEditingPersonId(c.person_id!)}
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
      )}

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

      {/* Modal Unificado Compartilhado: Editar Contato & Vincular a Pessoa */}
      <ConversaContactEditModal
        open={Boolean(editingContact)}
        workspaceId={workspaceId}
        contact={editingContact}
        onClose={() => setEditingContact(null)}
        onSaved={async () => {
          setEditingContact(null);
          await fetchContacts();
        }}
      />

      <PersonFormModal
        open={Boolean(editingPersonId)}
        workspaceId={workspaceId}
        currentUserRole={activeWorkspace.role}
        personId={editingPersonId}
        onClose={() => setEditingPersonId(null)}
        onSaved={async () => {
          setEditingPersonId(null);
          await fetchContacts();
        }}
      />

      <AutoCadastroInviteModal
        open={Boolean(autoCadastroContact)}
        workspaceId={workspaceId}
        presetRoles={["contact", "customer"]}
        conversaContact={autoCadastroContact}
        onClose={() => setAutoCadastroContact(null)}
      />
    </div>
  );
};

export default ConversaContactsView;
