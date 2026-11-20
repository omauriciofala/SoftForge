import { IconSparkles } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "ai_chat",
  appId: "home",
  slug: "chat",
  aliases: ["assistente", "ai_chat", "ai-chat", "chat-ia", "assistant", "copiloto"],
  label: "Assistente IA",
  icon: IconSparkles,
  category: "addon",
  order: 5,
  showInSidebar: true,
  customShellLayout: true,
};
