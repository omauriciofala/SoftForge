import { IconHome } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "startpage",
  appId: "home",
  slug: "inicio",
  aliases: ["startpage", "launchpad"],
  label: "Início",
  icon: IconHome,
  category: "core",
  order: 1,
  showInSidebar: true,
  customShellLayout: true,
};
