import { IconChartPie } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_cost_centers",
  appId: "financas",
  slug: "centros-de-custo",
  aliases: ["costcenters", "cost_centers", "centro-de-custos"],
  label: "Centro de Custos",
  icon: IconChartPie,
  category: "addon",
  order: 60,
  showInSidebar: false,
};
