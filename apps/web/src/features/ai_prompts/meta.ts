import { IconTemplate } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "ai_prompts",
  appId: "agentico",
  slug: "prompts",
  aliases: ["biblioteca-prompts", "prompt-templates", "ai-prompts"],
  label: "Prompts",
  icon: IconTemplate,
  exportName: "AiPromptsView",
  category: "addon",
  order: 14,
  showInSidebar: true,
  sidebarSection: "Plataforma IA",
};
