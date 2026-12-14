import { IconCar } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "carroz",
  appId: "carroz",
  slug: "painel",
  aliases: ["carroz", "estoque", "veiculos", "revenda"],
  label: "Carroz",
  icon: IconCar,
  exportName: "CarrozView",
  category: "addon",
  order: 1,
  showInSidebar: true,
  sidebarSection: "Revenda",
  mobileReady: true,
};
