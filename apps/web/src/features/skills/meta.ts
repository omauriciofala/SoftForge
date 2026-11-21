import { IconSparkles } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "skills",
  appId: "agentico",
  slug: "skills",
  aliases: ["hub-skills", "agent-skills", "purple-skills", "catalogo-skills"],
  label: "Skills",
  icon: IconSparkles,
  category: "addon",
  order: 16,
  showInSidebar: true,
  sidebarSection: "Plataforma IA",
};
