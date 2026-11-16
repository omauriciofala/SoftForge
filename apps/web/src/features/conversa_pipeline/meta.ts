import { IconLayoutKanban } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_pipeline",
  appId: "conversa",
  slug: "pipeline",
  aliases: ["kanban", "funil"],
  label: "Pipeline",
  icon: IconLayoutKanban,
  category: "addon",
  order: 40,
  showInSidebar: true,
};
