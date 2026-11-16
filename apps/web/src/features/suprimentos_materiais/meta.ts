import { IconPackages } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_materiais",
  appId: "suprimentos",
  slug: "materiais",
  aliases: ["materials", "catalogo-materiais", "skus"],
  label: "Catálogo de Materiais",
  icon: IconPackages,
  category: "addon" as const,
  order: 50,
  showInSidebar: true,
};
