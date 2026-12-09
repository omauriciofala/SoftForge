import { IconUser } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "profile",
  appId: "conta",
  slug: "perfil",
  aliases: [
    "dados",
    "profile",
    "meu-perfil",
    "minha-conta",
    "empresa",
    "tenant",
    "identidade",
    "personalizacao",
  ],
  label: "Perfil",
  icon: IconUser,
  category: "core",
  order: 10,
  showInSidebar: true,
  sidebarSection: "Identidade",
};
