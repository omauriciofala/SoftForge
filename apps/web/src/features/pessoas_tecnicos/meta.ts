import { IconTools } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_tecnicos",
  appId: "pessoas",
  slug: "tecnicos",
  aliases: ["tecnicos-campo", "field-workers", "tecnicos"],
  label: "Técnicos de Campo",
  icon: IconTools,
  exportName: "PessoasTecnicosView",
  category: "addon",
  order: 60,
  showInSidebar: true,
  sidebarSection: "Operação de Campo",
};
