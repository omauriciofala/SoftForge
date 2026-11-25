import { IconStar } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_favorites",
  appId: "conversa",
  slug: "favoritos",
  aliases: ["favorites", "pastas-favoritos"],
  label: "Favoritos",
  icon: IconStar,
  exportName: "ConversaFavoritesView",
  category: "addon",
  order: 25,
  showInSidebar: false,
  sidebarSection: "Atendimento",
  customShellLayout: true,
};
