import { IconBuildingWarehouse } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_depositos",
  appId: "suprimentos",
  slug: "depositos",
  aliases: ["stock_depots", "depositos-fisicos", "almoxarifados"],
  label: "Depósitos Físicos",
  icon: IconBuildingWarehouse,
  category: "addon" as const,
  order: 80,
  showInSidebar: false,
};
