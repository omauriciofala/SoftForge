import { IconArrowsExchange } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_tipos_movimentacao",
  appId: "suprimentos",
  slug: "tipos-movimentacao",
  aliases: ["stock_operation_types", "naturezas-estoque"],
  label: "Tipos de Movimentação",
  icon: IconArrowsExchange,
  category: "addon" as const,
  order: 100,
  showInSidebar: false,
};
