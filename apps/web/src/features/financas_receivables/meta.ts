import { IconArrowDownLeft } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_receivables",
  appId: "financas",
  slug: "contas-a-receber",
  aliases: ["receivables", "receber", "receitas"],
  label: "Contas a Receber",
  icon: IconArrowDownLeft,
  category: "addon",
  order: 40,
  showInSidebar: true,
};
