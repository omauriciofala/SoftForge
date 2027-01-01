import {
  IconKey,
  IconMail,
  IconShieldCheck,
  IconShieldLock,
  IconUsers,
} from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const MEMBERS_SUB_NAV: SubNavGroup[] = [
  {
    id: "usuarios-acesso",
    label: "Usuários & Acesso",
    items: [
      {
        id: "membros",
        title: "Usuários Ativos",
        summary: "Usuários com acesso ao Workspace, vínculo em Pessoas e cargos RBAC",
        icon: IconUsers,
      },
      {
        id: "convites",
        title: "Convites Pendentes",
        summary: "Links de adesão enviados por e-mail (7 dias) e tokens ativos",
        icon: IconMail,
      },
    ],
  },
  {
    id: "governanca-rbac",
    label: "Governança & RBAC",
    items: [
      {
        id: "papeis",
        title: "Papéis & Cargos",
        summary: "Papéis nativos e criação de cargos customizados",
        icon: IconShieldLock,
      },
      {
        id: "permissoes",
        title: "Matriz de Permissões",
        summary: "Permissões granulares por papel e módulo (slice)",
        icon: IconKey,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "members",
  appId: "pessoas",
  slug: "usuarios",
  aliases: ["equipe", "members", "rbac", "membros", "usuarios-acesso"],
  label: "Usuários",
  icon: IconShieldCheck,
  category: "core",
  order: 45,
  showInSidebar: true,
  mobileReady: true,
  subNavSearchPlaceholder: "Filtrar seção de usuários...",
  subNav: MEMBERS_SUB_NAV,
};
