import { IconClipboardList } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_inventario",
  appId: "suprimentos",
  slug: "inventario",
  aliases: ["stock_inventory", "balanco", "inventario-depositos"],
  label: "Inventários",
  icon: IconClipboardList,
  category: "addon" as const,
  order: 30,
  showInSidebar: true,
};
