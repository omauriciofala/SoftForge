import { IconRobot } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "ai_assistants",
  appId: "agentico",
  slug: "assistentes",
  aliases: ["assistentes-ia", "ai-assistants", "personas"],
  label: "Assistentes",
  icon: IconRobot,
  exportName: "AiAssistantsView",
  category: "addon",
  order: 12,
  showInSidebar: true,
  sidebarSection: "Plataforma IA",
};
