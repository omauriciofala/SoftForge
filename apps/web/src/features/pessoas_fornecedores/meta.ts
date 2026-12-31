import { IconBuildingStore } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_fornecedores",
  appId: "pessoas",
  slug: "fornecedores",
  aliases: ["suppliers", "providers"],
  label: "Fornecedores",
  icon: IconBuildingStore,
  category: "addon",
  order: 30,
  showInSidebar: true,
  mobileReady: true,
};
