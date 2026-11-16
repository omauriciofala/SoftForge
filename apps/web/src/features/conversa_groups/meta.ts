import { IconUsersGroup } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_groups",
  appId: "conversa",
  slug: "grupos",
  aliases: ["groups", "grupos-whatsapp"],
  label: "Grupos",
  icon: IconUsersGroup,
  category: "addon",
  order: 20,
  showInSidebar: true,
  customShellLayout: true,
};
