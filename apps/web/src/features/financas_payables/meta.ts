import { IconArrowUpRight } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_payables",
  appId: "financas",
  slug: "contas-a-pagar",
  aliases: ["payables", "pagar", "despesas"],
  label: "Contas a Pagar",
  icon: IconArrowUpRight,
  category: "addon",
  order: 30,
  showInSidebar: true,
};
