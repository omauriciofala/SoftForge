import { IconUsersGroup } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_grupos",
  appId: "pessoas",
  slug: "grupos",
  aliases: ["groups", "persons_groups", "grupos-de-pessoas"],
  label: "Grupos de Pessoas",
  icon: IconUsersGroup,
  category: "addon",
  order: 50,
  showInSidebar: false,
  mobileReady: true,
};
