import {
  IconActivity,
  IconEye,
  IconShieldCheck,
} from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const AUDIT_SUB_NAV: SubNavGroup[] = [
  {
    id: "auditoria-geral",
    label: "Auditoria",
    items: [
      {
        id: "compliance",
        title: "Compliance",
        summary: "Trilha de auditoria e histórico imutável de eventos",
        icon: IconShieldCheck,
      },
      {
        id: "incidentes",
        title: "Incidentes Técnicos",
        summary: "Flight Recorder, 500s e requisições lentas (>1s)",
        icon: IconActivity,
      },
      {
        id: "observador",
        title: "Observador",
        summary: "Relatório de observação dos logs de produção e dev",
        icon: IconEye,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "audit",
  appId: "core",
  slug: "auditoria",
  aliases: ["audit"],
  label: "Auditoria",
  icon: IconShieldCheck,
  category: "core",
  order: 90,
  showInSidebar: true,
  sidebarSection: "Governança",
  subNavSearchPlaceholder: "Filtrar auditoria...",
  subNav: AUDIT_SUB_NAV,
};
