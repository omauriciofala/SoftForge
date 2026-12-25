import { IconCircleDot, IconFlask } from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const DESIGN_PROTOTYPES_SUB_NAV: SubNavGroup[] = [
  {
    id: "prototipos-agentico",
    label: "Orquestração",
    items: [
      {
        id: "solicitacoes",
        title: "Solicitações",
        summary: "Fluxo estilo GitHub Issues com projetos, etiquetas, conversa e tarefas.",
        icon: IconCircleDot,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "design_prototypes",
  appId: "design",
  slug: "prototipos",
  aliases: ["prototipo", "prototypes", "laboratorio-prototipos"],
  label: "Protótipos",
  icon: IconFlask,
  exportName: "DesignPrototypesView",
  category: "addon",
  order: 30,
  showInSidebar: true,
  sidebarSection: "Laboratório",
  omitDefaultSubNavSlug: true,
  subNavSearchPlaceholder: "Filtrar protótipo...",
  subNav: DESIGN_PROTOTYPES_SUB_NAV,
};
