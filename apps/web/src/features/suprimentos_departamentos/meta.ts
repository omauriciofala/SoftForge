import { IconFolders } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "suprimentos_departamentos",
  appId: "suprimentos",
  slug: "departamentos",
  aliases: ["stock_departments", "setores"],
  label: "Departamentos / Setores",
  icon: IconFolders,
  category: "addon" as const,
  order: 90,
  showInSidebar: false,
};
