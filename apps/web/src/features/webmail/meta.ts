import { IconInbox } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "webmail",
  appId: "email",
  slug: "inbox",
  aliases: ["entrada", "caixa-de-entrada", "email", "webmail"],
  label: "Entrada",
  icon: IconInbox,
  exportName: "WebmailView",
  category: "addon",
  order: 10,
  showInSidebar: true,
  sidebarSection: "Caixas",
  customShellLayout: true,
} as const;
