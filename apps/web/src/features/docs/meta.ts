import { IconBooks } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "docs",
  appId: "docs",
  slug: "estantes",
  aliases: ["docs", "doc-estantes", "wiki"],
  label: "Estantes",
  icon: IconBooks,
  exportName: "DocsAdminView",
  category: "addon",
  order: 1,
  showInSidebar: true,
  sidebarSection: "Acervo",
};
