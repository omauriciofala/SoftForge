import {
  IconActivity,
  IconChartFunnel,
  IconTargetArrow,
} from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const RESULTS_SUB_NAV: SubNavGroup[] = [
  {
    id: "resultados-e-capi",
    label: "Resultados & CAPI",
    items: [
      {
        id: "funil-vendas",
        title: "Funil de Vendas",
        summary: "Volume financeiro e conversão por estágio",
        icon: IconChartFunnel,
      },
      {
        id: "performance-ia",
        title: "Performance da IA",
        summary: "Cobertura autônoma e qualidade do Juiz IA",
        icon: IconActivity,
      },
      {
        id: "atribuicao-capi",
        title: "Atribuição CAPI",
        summary: "Sinais Click-to-WhatsApp e Meta Conversions API",
        icon: IconTargetArrow,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_results",
  appId: "conversa",
  slug: "resultados",
  aliases: ["results", "capi", "analytics"],
  label: "Resultados",
  icon: IconChartFunnel,
  category: "addon",
  order: 80,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção de resultados...",
  subNav: RESULTS_SUB_NAV,
};
