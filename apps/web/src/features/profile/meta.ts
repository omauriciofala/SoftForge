import { IconMapPin, IconShieldLock, IconUser } from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const PROFILE_SUB_NAV: SubNavGroup[] = [
  {
    id: "minha-conta",
    label: "Minha Conta",
    items: [
      { id: "dados", title: "Perfil", icon: IconUser },
      { id: "endereco", title: "Endereço", icon: IconMapPin },
      { id: "seguranca", title: "Segurança", icon: IconShieldLock },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "profile",
  slug: "perfil",
  aliases: ["profile", "meu-perfil", "minha-conta"],
  label: "Meu Perfil",
  icon: IconUser,
  category: "core",
  order: 120,
  showInSidebar: false,
  subNavSearchPlaceholder: "Filtrar seção da conta...",
  subNav: PROFILE_SUB_NAV,
};
