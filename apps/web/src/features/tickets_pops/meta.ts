import { IconServer } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "tickets_pops",
  appId: "tickets",
  slug: "pops",
  aliases: ["pops", "occur-pop", "infraestrutura", "pop-points"],
  label: "POPs & Infraestrutura",
  icon: IconServer,
  exportName: "TicketsPopsView",
  category: "addon",
  order: 35,
  showInSidebar: true,
};
