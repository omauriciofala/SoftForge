import { IconTools } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_servicos",
  appId: "suprimentos",
  slug: "servicos",
  aliases: ["services", "catalogo-servicos"],
  label: "Catálogo de Serviços",
  icon: IconTools,
  category: "addon" as const,
  order: 60,
  showInSidebar: true,
};
