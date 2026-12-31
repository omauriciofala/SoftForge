import { IconIdBadge2 } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "pessoas_colaboradores",
  appId: "pessoas",
  slug: "colaboradores",
  aliases: ["employees", "workers", "funcionarios", "equipe-interna"],
  label: "Colaboradores",
  icon: IconIdBadge2,
  category: "addon",
  order: 40,
  showInSidebar: true,
  mobileReady: true,
};
