import { IconCpu } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "ai_providers",
  appId: "agentico",
  slug: "provedores",
  aliases: ["provedores-ia", "ai-providers", "catalogo-ia", "modelos"],
  label: "Provedores",
  icon: IconCpu,
  exportName: "AiProvidersView",
  category: "addon",
  order: 10,
  showInSidebar: true,
  sidebarSection: "Plataforma IA",
};
