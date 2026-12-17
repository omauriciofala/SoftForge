import { IconReceipt } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_faturas",
  appId: "pessoas",
  slug: "faturas",
  aliases: ["faturas-tecnicos", "worker-invoices", "lancamentos-tecnicos"],
  label: "Faturas de Técnicos",
  icon: IconReceipt,
  exportName: "PessoasFaturasView",
  category: "addon",
  order: 70,
  showInSidebar: true,
  sidebarSection: "Operação de Campo",
};
