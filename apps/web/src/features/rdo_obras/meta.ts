import { IconBuildingFactory2 } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "rdo_obras",
  appId: "obras",
  slug: "painel",
  aliases: ["obras", "rdo-obras", "diario-de-obra"],
  label: "Obras & RDO",
  icon: IconBuildingFactory2,
  exportName: "RdoObrasView",
  category: "addon",
  order: 1,
  showInSidebar: true,
  sidebarSection: "Operações de Campo",
};
