import {
  IconBrandGoogle,
  IconBrandInstagram,
  IconMessageCircle,
} from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const SOCIAL_SUB_NAV: SubNavGroup[] = [
  {
    id: "canais-publicos",
    label: "Engajamento & Reputação",
    items: [
      {
        id: "comentarios",
        title: "Comentários (IG & FB)",
        summary: "Comentários públicos em posts do Instagram e Facebook",
        icon: IconBrandInstagram,
      },
      {
        id: "avaliacoes",
        title: "Avaliações (Google)",
        summary: "Reviews de 1 a 5 estrelas no Google Meu Negócio",
        icon: IconBrandGoogle,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_social",
  appId: "conversa",
  slug: "social",
  aliases: ["comentarios", "avaliacoes", "gbp", "instagram"],
  label: "Social & GBP",
  icon: IconMessageCircle,
  category: "addon",
  order: 30,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção social...",
  subNav: SOCIAL_SUB_NAV,
};
