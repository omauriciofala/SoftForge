import { IconMountain } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "legendarios",
  appId: "legendarios",
  slug: "painel",
  aliases: ["legendarios", "valedasmesas", "bora-legendario", "patches"],
  label: "Legendários",
  icon: IconMountain,
  exportName: "LegendariosView",
  category: "addon",
  order: 1,
  showInSidebar: true,
  sidebarSection: "Comunidade",
};
