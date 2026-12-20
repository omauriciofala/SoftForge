import { IconHome } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_overview",
  appId: "financas",
  slug: "inicio",
  aliases: ["visao-geral", "overview", "dashboard"],
  label: "Início",
  icon: IconHome,
  category: "addon",
  order: 5,
  showInSidebar: true,
  sidebarSection: "Visão Geral",
};
