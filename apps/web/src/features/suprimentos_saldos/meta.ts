import { IconBuildingStore } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_saldos",
  appId: "suprimentos",
  slug: "saldos",
  aliases: ["stock_list", "saldos-de-estoque", "estoque"],
  label: "Saldos de Estoque",
  icon: IconBuildingStore,
  category: "addon" as const,
  order: 10,
  showInSidebar: true,
};
