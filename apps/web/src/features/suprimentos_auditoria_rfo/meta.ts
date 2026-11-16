import { IconFileCheck } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_auditoria_rfo",
  appId: "suprimentos",
  slug: "auditoria-ram",
  aliases: ["auditoria-rfo", "stock_check_rfo", "ram", "rfo", "auditoria-baixas"],
  label: "Auditoria de RAM",
  icon: IconFileCheck,
  category: "addon" as const,
  order: 70,
  showInSidebar: true,
};
