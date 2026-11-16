import { IconFolders } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_categories",
  appId: "financas",
  slug: "categorias",
  aliases: ["categories", "financial_categories", "categorias-financeiras", "naturezas"],
  label: "Categorias Financeiras",
  icon: IconFolders,
  category: "addon",
  order: 70,
  showInSidebar: false,
};
