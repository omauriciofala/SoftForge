import { IconCategory } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "tickets_categorias",
  appId: "tickets",
  slug: "cat",
  aliases: ["categorias", "tipos-de-rede", "tickets-categories"],
  label: "Categorias / Tipos de Rede",
  icon: IconCategory,
  exportName: "TicketsCategoriasView",
  category: "addon",
  order: 85,
  showInSidebar: false,
};
