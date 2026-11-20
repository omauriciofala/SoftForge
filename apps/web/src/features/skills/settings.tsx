import { IconNews, IconPlugConnected } from "@tabler/icons-react";
import type {
  AuxiliaryPageRouteLink,
  SliceSettingsContribution,
} from "@/features/settings-registry";

const SKILLS_AUXILIARY_ROUTES: AuxiliaryPageRouteLink[] = [
  {
    id: "skills_catalogos",
    title: "Catálogos",
    description: "Endpoints MCP virtuais públicos e privados (/mcp/<slug>)",
    href: "/ia/skills/catalogos",
    icon: IconPlugConnected,
  },
  {
    id: "skills_blog",
    title: "Blog",
    description: "Artigos e documentação publicados na vitrine de skills",
    href: "/ia/skills/blog",
    icon: IconNews,
  },
];

export const SLICE_SETTINGS: SliceSettingsContribution[] = [
  {
    sliceIds: ["skills", "skills_catalogos", "skills_blog"],
    auxiliaryRoutes: SKILLS_AUXILIARY_ROUTES,
  },
  {
    sliceIds: ["skills"],
    relatedLinks: [
      {
        title: "Chaves de API",
        description: "Credenciais X-API-Key para catálogos MCP privados.",
        href: "/chaves",
      },
    ],
  },
  {
    sliceIds: ["skills_catalogos", "skills_blog"],
    relatedLinks: [
      {
        title: "Skills",
        description: "Voltar para a listagem inicial de pacotes SKILL.md.",
        href: "/ia/skills",
      },
      {
        title: "Chaves de API",
        description: "Credenciais X-API-Key para catálogos MCP privados.",
        href: "/chaves",
      },
    ],
  },
];
