import { IconUsersGroup } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_equipes",
  appId: "pessoas",
  slug: "equipes",
  aliases: ["equipes-campo", "teams", "field-teams"],
  label: "Equipes de Campo",
  icon: IconUsersGroup,
  exportName: "PessoasEquipesView",
  category: "addon",
  order: 55,
  showInSidebar: true,
  sidebarSection: "Operação de Campo",
};
