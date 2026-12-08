import { IconMail } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "toolbox",
  appId: "toolbox",
  slug: "importar-emails",
  aliases: ["toolbox", "importar", "gmail", "emails"],
  label: "Importar E-mails",
  icon: IconMail,
  exportName: "ToolBoxView",
  category: "addon",
  order: 1,
  showInSidebar: true,
  sidebarSection: "Migrações",
};
