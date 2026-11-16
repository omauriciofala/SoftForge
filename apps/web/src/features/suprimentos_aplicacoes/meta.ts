import { IconDeviceMobile } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_aplicacoes",
  appId: "suprimentos",
  slug: "aplicacoes",
  aliases: ["stock_app_control", "aplicacoes-app"],
  label: "Aplicações no App",
  icon: IconDeviceMobile,
  category: "addon" as const,
  order: 120,
  showInSidebar: false,
};
