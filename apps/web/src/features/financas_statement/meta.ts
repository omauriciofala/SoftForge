import { IconFileSpreadsheet } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_statement",
  appId: "financas",
  slug: "extrato",
  aliases: ["statement", "extrato-movimentacoes", "movimentacoes"],
  label: "Extrato",
  icon: IconFileSpreadsheet,
  category: "addon",
  order: 20,
  showInSidebar: true,
};
