import { IconUsers } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_todas",
  appId: "pessoas",
  slug: "todas",
  aliases: ["persons", "pessoas", "cadastro", "diretorio"],
  label: "Todas as Pessoas",
  icon: IconUsers,
  category: "addon",
  order: 10,
  showInSidebar: true,
  mobileReady: true,
};
