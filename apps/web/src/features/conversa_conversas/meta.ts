import { IconMessageSearch } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_conversas",
  appId: "conversa",
  slug: "conversas",
  aliases: ["conversa-auditoria", "auditoria-conversa"],
  label: "Auditoria de Conversa",
  icon: IconMessageSearch,
  category: "addon",
  order: 12,
  showInSidebar: false,
};
