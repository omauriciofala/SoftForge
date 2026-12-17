import { IconClockCheck } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_ponto",
  appId: "pessoas",
  slug: "ponto",
  aliases: ["ponto-tecnicos", "attendances", "presenca"],
  label: "Ponto & Presença",
  icon: IconClockCheck,
  exportName: "PessoasPontoView",
  category: "addon",
  order: 65,
  showInSidebar: true,
  sidebarSection: "Operação de Campo",
};
