import { IconBuilding } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "company",
  appId: "core",
  slug: "empresa",
  aliases: ["empresa", "tenant", "identidade", "personalizacao"],
  label: "Empresa",
  icon: IconBuilding,
  category: "core",
  order: 105,
  showInSidebar: true,
  sidebarSection: "Identidade & UI",
};
