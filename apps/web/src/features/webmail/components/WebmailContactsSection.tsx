import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { IconEdit, IconHistory, IconMailPlus } from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ListingFilters, ListingHeader } from "@/components/ui/page-header";
import { type WebmailContactItem, webmailApi, webmailKeys } from "../webmailApi";

export interface WebmailContactsSectionProps {
  workspaceId: string;
  onNavigate: (href: string) => void;
  onComposeTo: (recipient: { name?: string | null; email: string }) => void;
  onOpenPersonModal: (opts: { personId?: string | null; email: string; name: string }) => void;
}

export const WebmailContactsSection: React.FC<WebmailContactsSectionProps> = ({
  workspaceId,
  onNavigate,
  onComposeTo,
  onOpenPersonModal,
}) => {
  const [search, setSearch] = useState("");
  const [personTypeFilter, setPersonTypeFilter] = useState("all");
  const [page, setPage] = useState(1);
  const pageSize = 25;

  const contactsQuery = useQuery({
    queryKey: webmailKeys.contacts(workspaceId, {
      q: search.trim(),
      personType: personTypeFilter === "all" ? "" : personTypeFilter,
      limit: pageSize,
      offset: (page - 1) * pageSize,
    }),
    queryFn: () =>
      webmailApi.listContacts(workspaceId, {
        q: search.trim() || undefined,
        personType: personTypeFilter === "all" ? undefined : personTypeFilter,
        limit: pageSize,
        offset: (page - 1) * pageSize,
      }),
    enabled: Boolean(workspaceId),
  });

  const items = contactsQuery.data?.items || [];
  const total = contactsQuery.data?.total || 0;

  const openHistory = (contact: WebmailContactItem) => {
    onNavigate(`/mail/contatos/${encodeURIComponent(contact.slug || contact.id)}`);
  };

  return (
    <div
      data-testid="webmail-contacts-section"
      className="flex-1 min-w-0 h-full overflow-y-auto p-4 md:p-6 space-y-4"
    >
      <ListingHeader
        title="Contatos de E-mail"
        subtitle="Pessoas com e-mail cadastrado e histórico unificado em todas as contas."
        sliceId="webmail_contacts"
        sliceLabel="Contatos"
        sliceSlug="contatos"
        primaryActionLabel="Nova Pessoa"
        onPrimaryAction={() => onOpenPersonModal({ email: "", name: "" })}
      />

      <ListingFilters
        tableKey="webmail-contacts"
        showColumnSelector={false}
        tabs={[
          { id: "all", label: "Todos" },
          { id: "PF", label: "Pessoa Física" },
          { id: "PJ", label: "Pessoa Jurídica" },
        ]}
        activeTab={personTypeFilter}
        onTabChange={(tabId) => {
          setPersonTypeFilter(tabId);
          setPage(1);
        }}
        searchValue={search}
        onSearchChange={(val) => {
          setSearch(val);
          setPage(1);
        }}
        searchPlaceholder="Buscar por nome, e-mail ou telefone..."
      />

      <DataTableCard
        tableKey="webmail-contacts"
        pagination={{
          page,
          pageSize,
          totalItems: total,
          onPageChange: setPage,
        }}
      >
        {contactsQuery.isLoading ? (
          <div className="py-12 text-center text-xs text-muted-foreground">
            Carregando contatos de e-mail...
          </div>
        ) : items.length === 0 ? (
          <EmptyState
            title="Nenhum contato com e-mail encontrado"
            description="Cadastre uma Pessoa com e-mail principal para acompanhar o histórico cruzado das contas."
            actionLabel="Nova Pessoa"
            onAction={() => onOpenPersonModal({ email: "", name: "" })}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border bg-muted/40 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">Nome</th>
                  <th className="px-4 py-2.5 font-semibold">E-mail</th>
                  <th className="px-4 py-2.5 font-semibold">Telefone</th>
                  <th className="px-4 py-2.5 font-semibold">Cidade/UF</th>
                  <th className="px-4 py-2.5 font-semibold text-right w-20">Ações</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((contact) => {
                  const phone = contact.mobile_phone || contact.whatsapp_phone || "—";
                  const location = contact.city
                    ? `${contact.city}${contact.state ? `/${contact.state}` : ""}`
                    : "—";
                  return (
                    <tr
                      key={contact.id}
                      onClick={() => openHistory(contact)}
                      className="cursor-pointer transition-colors hover:bg-muted/40"
                    >
                      <td className="px-4 py-2.5">
                        <div className="font-medium text-foreground">{contact.name}</div>
                        {contact.profile_name && (
                          <div className="text-[11px] text-muted-foreground">
                            {contact.profile_name}
                          </div>
                        )}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-[11px] text-foreground">
                        {contact.email}
                      </td>
                      <td className="px-4 py-2.5 text-muted-foreground">{phone}</td>
                      <td className="px-4 py-2.5 text-muted-foreground">{location}</td>
                      <td
                        className="px-4 py-2.5 text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="inline-flex justify-end">
                          <ActionMenu align="right" title={`Ações para ${contact.name}`}>
                            <ActionMenuItem
                              icon={<IconHistory size={14} />}
                              label="Ver e-mails"
                              onClick={() => openHistory(contact)}
                            />
                            <ActionMenuItem
                              icon={<IconMailPlus size={14} />}
                              label="Escrever e-mail"
                              onClick={() =>
                                onComposeTo({ name: contact.name, email: contact.email })
                              }
                            />
                            <ActionMenuItem
                              icon={<IconEdit size={14} />}
                              label="Editar cadastro"
                              onClick={() =>
                                onOpenPersonModal({
                                  personId: contact.id,
                                  email: contact.email,
                                  name: contact.name,
                                })
                              }
                            />
                          </ActionMenu>
                        </div>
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

export default WebmailContactsSection;
