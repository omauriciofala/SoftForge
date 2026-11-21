import { IconBrain } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "knowledge",
  appId: "agentico",
  slug: "rag",
  aliases: ["conhecimento", "knowledge", "pgvector"],
  label: "Conhecimento",
  icon: IconBrain,
  exportName: "KnowledgeView",
  category: "addon",
  order: 18,
  showInSidebar: true,
  sidebarSection: "Plataforma IA",
};
