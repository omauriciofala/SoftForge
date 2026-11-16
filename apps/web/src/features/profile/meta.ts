import { IconUser } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "profile",
  slug: "perfil",
  aliases: ["profile", "meu-perfil", "minha-conta"],
  label: "Meu Perfil",
  icon: IconUser,
  category: "core",
  order: 120,
  showInSidebar: false,
};
