import React from "react";
import { useQuery } from "@tanstack/react-query";
import {
  IconBrandWhatsapp,
  IconChevronRight,
  IconCopy,
  IconEdit,
  IconFileText,
  IconPhone,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { getInitials } from "@/components/ui/contact-avatar";
import { formatFileSize, type StoredFileItem, withAuthMediaUrl } from "@/features/storage/types";
import {
  buildPhoneCallUrl,
  buildWhatsAppUrl,
  formatCpfCnpj,
  formatPhoneBr,
  getPersonRoleLabels,
  isoToBrDate,
  normalizePersonNameUppercase,
  onlyDigits,
  PERSON_STATUS_LABELS,
  type PessoasPerson,
} from "../pessoasApi";

export const personDocumentsQueryKey = (workspaceId: string, personId: string) => [
  "pessoas",
  "celular-documentos",
  workspaceId,
  personId,
];

const ACTION_CLASS =
  "flex min-h-16 flex-col items-center justify-center gap-1.5 rounded-xl border border-border bg-card px-1 text-xs font-semibold text-foreground transition-colors active:bg-muted disabled:opacity-45";

const LinkAction: React.FC<{
  label: string;
  href: string | null;
  external?: boolean;
  icon: React.ReactNode;
}> = ({ label, href, external, icon }) =>
  href ? (
    <a
      href={href}
      className={ACTION_CLASS}
      {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}
    >
      {icon}
      {label}
    </a>
  ) : (
    <button type="button" disabled className={ACTION_CLASS}>
      {icon}
      {label}
    </button>
  );

const Section: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <section aria-label={title} className="space-y-2">
    <h2 className="text-sm font-semibold text-muted-foreground">{title}</h2>
    <div className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-card">
      {children}
    </div>
  </section>
);

const Fields: React.FC<{ items: Array<[label: string, value: string | null | undefined]> }> = ({
  items,
}) => (
  <dl className="divide-y divide-border">
    {items.map(([label, value]) => (
      <div key={label} className="px-3.5 py-2.5">
        <dt className="text-xs text-muted-foreground">{label}</dt>
        <dd className="select-text whitespace-pre-wrap break-words text-sm text-foreground">
          {value?.trim() || "Não informado"}
        </dd>
      </div>
    ))}
  </dl>
);

const PersonDocuments: React.FC<{ workspaceId: string; personId: string }> = ({
  workspaceId,
  personId,
}) => {
  const query = useQuery({
    queryKey: personDocumentsQueryKey(workspaceId, personId),
    queryFn: async () => {
      const res = await AXIOS_INSTANCE.get<StoredFileItem[]>(
        `/api/v1/workspaces/${workspaceId}/storage/persons/${personId}/files`
      );
      return Array.isArray(res.data) ? res.data : [];
    },
    staleTime: 0,
    gcTime: 0,
  });

  if (query.isPending) {
    return <p className="px-3.5 py-3 text-sm text-muted-foreground">Carregando...</p>;
  }
  if (!query.data) {
    return (
      <button
        type="button"
        onClick={() => void query.refetch()}
        className="min-h-12 w-full px-3.5 text-left text-sm text-foreground"
      >
        Não foi possível carregar os documentos. Tentar
      </button>
    );
  }
  if (query.data.length === 0) {
    return <p className="px-3.5 py-3 text-sm text-muted-foreground">Nenhum documento.</p>;
  }
  return (
    <>
      {query.data.map((file) => (
        <a
          key={file.id}
          href={withAuthMediaUrl(file.download_url)}
          target="_blank"
          rel="noopener noreferrer"
          className="flex min-h-14 items-center gap-3 px-3.5 py-2 active:bg-muted"
        >
          <IconFileText size={20} className="shrink-0 text-primary" />
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm text-foreground">{file.filename}</span>
            <span className="block text-xs text-muted-foreground">
              {formatFileSize(file.file_size_bytes)}
            </span>
          </span>
          <IconChevronRight size={18} className="shrink-0 text-muted-foreground" />
        </a>
      ))}
    </>
  );
};

export interface PersonMobileCardProps {
  workspaceId: string;
  person: PessoasPerson;
  onCopy?: () => void;
  onEdit?: () => void;
}

/** Ficha de leitura de uma pessoa no celular, com as ações mais usadas no topo. */
export const PersonMobileCard: React.FC<PersonMobileCardProps> = ({
  workspaceId,
  person,
  onCopy,
  onEdit,
}) => {
  const name = normalizePersonNameUppercase(person.name);
  const isCompany = person.person_type === "PJ";
  const doc = onlyDigits(person.doc_num) ? formatCpfCnpj(person.doc_num) : null;
  const street = [person.addr_street, person.addr_number, person.addr_complement]
    .filter(Boolean)
    .join(", ");
  const city = [person.addr_city, person.addr_state].filter(Boolean).join(" / ");
  const groups = (person.groups ?? []).map((g) => g.name).join(", ");

  return (
    <article aria-label={name} className="space-y-5">
      <div className="flex items-center gap-3">
        <span
          aria-hidden="true"
          className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-primary/10 text-base font-semibold text-primary"
        >
          {getInitials(name)}
        </span>
        <div className="min-w-0">
          <h2 className="break-words text-base font-semibold leading-tight text-foreground">
            {name}
          </h2>
          <p className="mt-0.5 text-sm text-muted-foreground">
            {getPersonRoleLabels(person).join(" · ") || "Sem tipo definido"}
          </p>
        </div>
      </div>

      <div className="grid auto-cols-fr grid-flow-col gap-2">
        {onCopy && (
          <button type="button" onClick={onCopy} className={ACTION_CLASS}>
            <IconCopy size={20} />
            Copiar
          </button>
        )}
        <LinkAction
          label="WhatsApp"
          href={buildWhatsAppUrl(person.ct_whatsapp_phone || person.ct_mobile_phone)}
          external
          icon={<IconBrandWhatsapp size={20} />}
        />
        <LinkAction
          label="Ligar"
          href={buildPhoneCallUrl(
            person.ct_mobile_phone || person.ct_whatsapp_phone || person.ct_landline_phone
          )}
          icon={<IconPhone size={20} />}
        />
        {onEdit && (
          <button type="button" onClick={onEdit} className={ACTION_CLASS}>
            <IconEdit size={20} />
            Editar
          </button>
        )}
      </div>

      <Section title="Dados">
        <Fields
          items={[
            [isCompany ? "CNPJ" : "CPF", doc],
            ...((isCompany
              ? [
                  ["Nome fantasia", person.profile_name],
                  ["Inscrição estadual", person.pj_state_number],
                ]
              : [
                  ["RG", person.pf_rg],
                  ["Nome da mãe", normalizePersonNameUppercase(person.mother_name)],
                  ["Nascimento", isoToBrDate(person.pf_birth_date)],
                ]) as Array<[string, string | null]>),
            ["Situação", PERSON_STATUS_LABELS[person.status]],
            ...(groups ? ([["Grupos", groups]] as Array<[string, string]>) : []),
            ...(person.notes ? ([["Observações", person.notes]] as Array<[string, string]>) : []),
          ]}
        />
      </Section>

      <Section title="Contato">
        <Fields
          items={[
            ["Celular", formatPhoneBr(person.ct_mobile_phone)],
            ["WhatsApp", formatPhoneBr(person.ct_whatsapp_phone)],
            ["Telefone fixo", formatPhoneBr(person.ct_landline_phone)],
            ["E-mail", person.ct_main_email],
          ]}
        />
      </Section>

      <Section title="Endereço">
        <Fields
          items={[
            ["Endereço", street],
            ["Bairro", person.addr_neighborhood],
            ["Cidade", city],
            ["CEP", person.addr_postcode],
          ]}
        />
      </Section>

      <Section title="Documentos">
        <PersonDocuments workspaceId={workspaceId} personId={person.id} />
      </Section>
    </article>
  );
};
