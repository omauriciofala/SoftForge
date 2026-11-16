import { IconArrowsLeftRight } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_movimentacoes",
  appId: "suprimentos",
  slug: "movimentacoes",
  aliases: ["stock_operations", "operacoes", "entradas-saidas"],
  label: "Movimentações",
  icon: IconArrowsLeftRight,
  category: "addon" as const,
  order: 20,
  showInSidebar: true,
};
