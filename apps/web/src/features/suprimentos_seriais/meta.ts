import { IconBarcode } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_seriais",
  appId: "suprimentos",
  slug: "seriais",
  aliases: ["stock_serials", "estoque-serializado", "numeros-de-serie"],
  label: "Estoque Serializado",
  icon: IconBarcode,
  category: "addon" as const,
  order: 40,
  showInSidebar: true,
};
