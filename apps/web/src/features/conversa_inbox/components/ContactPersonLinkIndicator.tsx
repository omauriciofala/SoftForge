import React from "react";
import { IconBuilding, IconUserCheck } from "@tabler/icons-react";
import { cn } from "@/lib/utils";

export type ContactPersonLinkKind = "person" | "organization" | null;

export interface ContactPersonLinkInput {
  personId?: string | null;
  personName?: string | null;
  organizationPersonId?: string | null;
  organizationPersonName?: string | null;
}

export interface ResolvedContactPersonLink {
  kind: ContactPersonLinkKind;
  tooltip: string;
  avatarRingClass: string;
}

/**
 * Resolve o tipo de vínculo (Pessoa prioritária sobre Organização), tooltip
 * descritivo e classe de anel do avatar para contatos em todo o CRM.
 */
export function resolveContactPersonLink(
  input: ContactPersonLinkInput
): ResolvedContactPersonLink {
  const cleanPersonName = (input.personName || "").trim();
  const cleanOrgName = (input.organizationPersonName || "").trim();
  const hasPerson = Boolean(input.personId || cleanPersonName);
  const hasOrg = Boolean(input.organizationPersonId || cleanOrgName);

  if (hasPerson) {
    const tooltip = cleanPersonName
      ? cleanOrgName
        ? `Pessoa: ${cleanPersonName} · Org: ${cleanOrgName}`
        : `Pessoa: ${cleanPersonName}`
      : cleanOrgName
        ? `Contato vinculado a Pessoa · Org: ${cleanOrgName}`
        : "Contato vinculado a Pessoa";

    return {
      kind: "person",
      tooltip,
      avatarRingClass: "ring-2 ring-primary/40 ring-offset-1 ring-offset-background",
    };
  }

  if (hasOrg) {
    const tooltip = cleanOrgName
      ? `Org: ${cleanOrgName}`
      : "Contato vinculado a Organização";

    return {
      kind: "organization",
      tooltip,
      avatarRingClass:
        "ring-2 ring-muted-foreground/35 ring-offset-1 ring-offset-background",
    };
  }

  return {
    kind: null,
    tooltip: "",
    avatarRingClass: "",
  };
}

/** Retorna as classes de anel do `<ContactAvatar />` conforme o vínculo. */
export function getContactPersonAvatarRingClass(
  input: ContactPersonLinkInput
): string {
  return resolveContactPersonLink(input).avatarRingClass;
}

export interface ContactPersonLinkIconProps extends ContactPersonLinkInput {
  size?: number;
  className?: string;
}

/**
 * Símbolo inline (`<span>`) para diferenciar contatos vinculados a Pessoa ou
 * Organização sem aninhar botões nem adicionar badges decorativos.
 */
export const ContactPersonLinkIcon: React.FC<ContactPersonLinkIconProps> = ({
  personId,
  personName,
  organizationPersonId,
  organizationPersonName,
  size = 14,
  className,
}) => {
  const resolved = resolveContactPersonLink({
    personId,
    personName,
    organizationPersonId,
    organizationPersonName,
  });

  if (!resolved.kind) return null;

  return (
    <span
      title={resolved.tooltip}
      aria-label={resolved.tooltip}
      data-testid="contact-person-link-icon"
      data-link-kind={resolved.kind}
      className={cn("inline-flex items-center shrink-0", className)}
    >
      {resolved.kind === "person" ? (
        <IconUserCheck
          size={size}
          stroke={2}
          className="text-primary"
          aria-hidden="true"
        />
      ) : (
        <IconBuilding
          size={size}
          stroke={1.9}
          className="text-muted-foreground"
          aria-hidden="true"
        />
      )}
    </span>
  );
};
