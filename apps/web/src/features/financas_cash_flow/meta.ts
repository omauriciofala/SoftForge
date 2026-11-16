import { IconArrowsLeftRight } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_cash_flow",
  appId: "financas",
  slug: "fluxo-de-caixa",
  aliases: ["cash_flow", "cash-flow", "fluxo"],
  label: "Fluxo de Caixa",
  icon: IconArrowsLeftRight,
  category: "addon",
  order: 10,
  showInSidebar: true,
};
