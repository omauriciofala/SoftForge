import { IconRulerMeasure } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_unidades",
  appId: "suprimentos",
  slug: "unidades",
  aliases: ["stock_units", "unidades-medida"],
  label: "Unidades de Medida",
  icon: IconRulerMeasure,
  category: "addon" as const,
  order: 110,
  showInSidebar: false,
};
