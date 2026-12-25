import {
  IconCircleCheck,
  IconCircleDot,
  IconGitPullRequest,
  IconInbox,
  IconMessages,
} from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const SOLICITACOES_SUB_NAV: SubNavGroup[] = [
  {
    id: "status-solicitacao",
    label: "Situação",
    items: [
      { id: "todas", title: "Todas", icon: IconInbox },
      { id: "aberta", title: "Abertas", icon: IconCircleDot },
      { id: "em_discussao", title: "Em discussão", icon: IconMessages },
      { id: "convertida", title: "Convertidas", icon: IconGitPullRequest },
      { id: "fechada", title: "Fechadas", icon: IconCircleCheck },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "solicitacoes",
  appId: "agentico",
  slug: "solicitacoes",
  aliases: ["issues", "solicitacao", "dev-solicitations"],
  label: "Solicitações",
  icon: IconCircleDot,
  category: "addon",
  order: 1,
  showInSidebar: true,
  sidebarSection: "Orquestração",
  subNavSearchPlaceholder: "Filtrar situação...",
  subNav: SOLICITACOES_SUB_NAV,
};
