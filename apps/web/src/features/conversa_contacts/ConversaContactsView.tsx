import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  IconBrandFacebook,
  IconBrandInstagram,
  IconBrandWhatsapp,
  IconEdit,
  IconHistory,
  IconMessageCircle,
  IconPlus,
  IconRefresh,
  IconTrash,
  IconUserPlus,
  IconUsers,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { parseAppRouteSegments } from "@/features/registry";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ClearableInput } from "@/components/ui/clearable-input";
import { ContactAvatar } from "@/components/ui/contact-avatar";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { SearchableSelect, type SearchableOption } from "@/components/ui/searchable-select";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { ContactHistoryPage } from "./ContactHistoryPage";

export { FEATURE_META } from "./meta";

interface ConversaContactItem {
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
  created_at: string;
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

export const ConversaContactsView: React.FC = () => {
  const { activeWorkspace } = useWorkspaces();
  const { navigate, segments } = useRouter();

  const historyContactId = useMemo(() => {
    const parsed = parseAppRouteSegments(segments);
    if (
      parsed.restSegments.length >= 2 &&
      parsed.restSegments[1]?.toLowerCase() === "historico"
    ) {
      return parsed.restSegments[0];
    }
    return null;
  }, [segments]);

  const [contacts, setContacts] = useState<ConversaContactItem[]>([]);
  const [loading, setLoading] = useState(false);

  const [searchQuery, setSearchQuery] = useState("");
  const [channelFilter, setChannelFilter] = useState("all");

  // Create form
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [newName, setNewName] = useState("");
  const [newPhone, setNewPhone] = useState("");
  const [newWaIdentity, setNewWaIdentity] = useState("");
  const [newChannel, setNewChannel] = useState("whatsapp");
  const [submitting, setSubmitting] = useState(false);

  // Edit contact modal inline
  const [editingContact, setEditingContact] = useState<ConversaContactItem | null>(null);
  const [editName, setEditName] = useState("");
  const [editPhone, setEditPhone] = useState("");

  const fetchContacts = useCallback(async () => {
    if (!activeWorkspace) return;
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (channelFilter !== "all") params.set("channel", channelFilter);
      if (searchQuery.trim()) params.set("q", searchQuery.trim());
      const res = await AXIOS_INSTANCE.get<ConversaContactItem[]>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts?${params.toString()}`
      );
      setContacts(res.data);
    } catch (err) {
      console.error("Erro ao carregar contatos:", err);
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, channelFilter, searchQuery]);

  useEffect(() => {
    fetchContacts();
  }, [fetchContacts]);

  const handleCreateContact = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !newName.trim()) return;
    setSubmitting(true);
    try {
      const identity =
        newWaIdentity.trim() || newPhone.trim() || `manual_${Date.now()}`;
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts`,
        {
          name: newName.trim(),
          name_source: "manual",
          wa_identity: identity,
          phone: newPhone.trim() || undefined,
          channel: newChannel,
          source: "organico",
        }
      );
      setShowCreateForm(false);
      setNewName("");
      setNewPhone("");
      setNewWaIdentity("");
      await fetchContacts();
    } catch (err) {
      console.error("Erro ao criar contato:", err);
    } finally {
      setSubmitting(false);
    }
  };

  const handleStartEdit = (contact: ConversaContactItem) => {
    setEditingContact(contact);
    setEditName(contact.name);
    setEditPhone(contact.phone || "");
  };

  const handleSaveEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeWorkspace || !editingContact || !editName.trim()) return;
    setSubmitting(true);
    try {
      await AXIOS_INSTANCE.patch(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts/${editingContact.id}`,
        {
          name: editName.trim(),
          phone: editPhone.trim() || undefined,
        }
      );
      setEditingContact(null);
      await fetchContacts();
    } catch (err) {
      console.error("Erro ao atualizar contato:", err);
    } finally {
      setSubmitting(false);
    }
  };

  const handleOpenConversation = async (contact: ConversaContactItem) => {
    if (!activeWorkspace) return;
    try {
      const res = await AXIOS_INSTANCE.post<{ id: string }>(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/threads`,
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
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.delete(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts/${contactId}`
      );
      await fetchContacts();
    } catch (err) {
      console.error("Erro ao excluir contato:", err);
    }
  };

  const handleEnrichContactBrasilApi = async (contactId: string) => {
    if (!activeWorkspace) return;
    try {
      await AXIOS_INSTANCE.post(
        `/api/v1/workspaces/${activeWorkspace.id}/conversa/contacts/${contactId}/enrich-brasilapi`,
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

  return (
    <div className="space-y-6">
      <ListingHeader
        title="Contatos Omnichannel"
        subtitle="Base unificada com wa_identity, nome manual e ficha JSONB."
        actions={
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              onClick={() => setShowCreateForm((prev) => !prev)}
            >
              <IconUserPlus className="mr-1.5 h-4 w-4" />
              Novo Contato
            </Button>
            <Button variant="outline" size="sm" onClick={fetchContacts}>
              <IconRefresh className="mr-1.5 h-4 w-4" />
              Atualizar
            </Button>
          </div>
        }
      />

      {showCreateForm && (
        <Card className="border-primary/30 bg-primary/5">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">Cadastrar Contato Manual</CardTitle>
            <CardDescription className="text-xs">
              Contatos criados ou editados manualmente recebem proteção contra sobrescrita de push_name.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={handleCreateContact}
              className="grid grid-cols-1 gap-3 md:grid-cols-5"
            >
              <ClearableInput
                placeholder="Nome completo"
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                onClear={() => setNewName("")}
              />
              <ClearableInput
                placeholder="Telefone (ex: 5511999998888)"
                value={newPhone}
                onChange={(e) => setNewPhone(e.target.value)}
                onClear={() => setNewPhone("")}
              />
              <ClearableInput
                placeholder="WA Identity (opcional @lid)"
                value={newWaIdentity}
                onChange={(e) => setNewWaIdentity(e.target.value)}
                onClear={() => setNewWaIdentity("")}
              />
              <SearchableSelect
                options={CREATE_CHANNEL_OPTIONS}
                value={newChannel}
                onChange={setNewChannel}
                placeholder="Canal"
              />
              <Button type="submit" size="sm" disabled={submitting}>
                <IconPlus className="mr-1.5 h-4 w-4" />
                Salvar
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      {editingContact && (
        <Card className="border-primary/40">
          <CardHeader className="pb-3">
            <CardTitle className="text-sm">
              Editar Contato (Congela name_source = manual)
            </CardTitle>
          </CardHeader>
          <CardContent>
            <form
              onSubmit={handleSaveEdit}
              className="grid grid-cols-1 gap-3 md:grid-cols-4"
            >
              <ClearableInput
                placeholder="Nome do contato"
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                onClear={() => setEditName("")}
              />
              <ClearableInput
                placeholder="Telefone"
                value={editPhone}
                onChange={(e) => setEditPhone(e.target.value)}
                onClear={() => setEditPhone("")}
              />
              <Button type="submit" size="sm" disabled={submitting}>
                Salvar
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setEditingContact(null)}
              >
                Cancelar
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      <ListingFilters
        searchValue={searchQuery}
        onSearchChange={setSearchQuery}
        searchPlaceholder="Buscar por nome, telefone ou wa_identity..."
        leftSlot={
          <span className="text-xs text-muted-foreground">
            Total: <strong className="text-foreground">{contacts.length}</strong> contato(s)
          </span>
        }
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

      <DataTableCard>
        {!loading && contacts.length === 0 ? (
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
                            {c.notes && (
                              <div className="text-[11px] text-muted-foreground truncate max-w-xs">
                                {c.notes}
                              </div>
                            )}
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
                        {c.wa_identity && (
                          <div className="font-mono text-[10px] opacity-75">
                            {c.wa_identity}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        {c.channel}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        <div>
                          {fichaCount > 0 ? `${fichaCount} atributo(s)` : "Vazia"}
                        </div>
                        {(c.ficha?.uf || c.ficha?.razao_social) && (
                          <div className="text-[10px] font-mono text-primary truncate max-w-[180px]">
                            {[c.ficha?.uf ? `${c.ficha.uf} (DDD ${c.ficha.ddd || ""})` : null, c.ficha?.razao_social]
                              .filter(Boolean)
                              .join(" • ")}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <ActionMenu align="right" title={`Ações de ${c.name}`}>
                          <ActionMenuItem
                            icon={<IconMessageCircle className="h-4 w-4" />}
                            onClick={() => handleOpenConversation(c)}
                          >
                            Abrir Conversa 1:1
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconHistory className="h-4 w-4" />}
                            onClick={() => navigate(`/crm/contatos/${c.id}/historico`)}
                          >
                            Histórico
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconEdit className="h-4 w-4" />}
                            onClick={() => handleStartEdit(c)}
                          >
                            Editar Nome (Manual)
                          </ActionMenuItem>
                          <ActionMenuItem
                            icon={<IconRefresh className="h-4 w-4" />}
                            onClick={() => handleEnrichContactBrasilApi(c.id)}
                          >
                            Detectar UF/DDD (BrasilAPI)
                          </ActionMenuItem>
                          <ActionMenuSeparator />
                          <ActionMenuItem
                            icon={<IconTrash className="h-4 w-4" />}
                            variant="danger"
                            onClick={() => handleDeleteContact(c.id)}
                          >
                            Excluir Contato
                          </ActionMenuItem>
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
    </div>
  );
};
export default ConversaContactsView;
