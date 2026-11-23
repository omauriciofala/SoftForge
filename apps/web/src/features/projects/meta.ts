import { IconFolders } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "projects",
  appId: "agentico",
  slug: "projetos",
  aliases: ["proj", "projects"],
  label: "Projetos",
  icon: IconFolders,
  exportName: "ProjectsView",
  category: "addon",
  order: 2,
  showInSidebar: true,
  sidebarSection: "Orquestração",
};
