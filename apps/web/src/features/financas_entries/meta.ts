import { IconListDetails } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_entries",
  appId: "financas",
  slug: "lancamentos",
  aliases: ["entries", "movimentos"],
  label: "Lançamentos",
  icon: IconListDetails,
  category: "addon",
  order: 8,
  showInSidebar: true,
  sidebarSection: "Caixa",
};
