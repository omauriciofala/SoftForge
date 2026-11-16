import { IconUsers } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_contacts",
  appId: "conversa",
  slug: "contatos",
  aliases: ["contacts", "clientes"],
  label: "Contatos",
  icon: IconUsers,
  category: "addon",
  order: 50,
  showInSidebar: true,
};
