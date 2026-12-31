import { IconUserCheck } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_clientes",
  appId: "pessoas",
  slug: "clientes",
  aliases: ["clients", "customers"],
  label: "Clientes",
  icon: IconUserCheck,
  category: "addon",
  order: 20,
  showInSidebar: true,
  mobileReady: true,
};
