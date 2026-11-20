import { IconBook2, IconPlugConnected, IconSparkles } from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const SKILLS_SUB_NAV: SubNavGroup[] = [
  {
    id: "skills-hub",
    label: "Hub de Skills",
    items: [
      {
        id: "acervo",
        title: "Skills",
        summary: "Pacotes SKILL.md, arquivos auxiliares e pacotes .zip",
        icon: IconBook2,
      },
      {
        id: "catalogos",
        title: "Catálogos",
        summary: "Endpoints MCP virtuais públicos e privados (/mcp/<slug>)",
        icon: IconPlugConnected,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "skills",
  appId: "agentico",
  slug: "skills",
  aliases: ["hub-skills", "agent-skills", "purple-skills", "catalogo-skills"],
  label: "Skills",
  icon: IconSparkles,
  category: "addon",
  order: 15,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção...",
  subNav: SKILLS_SUB_NAV,
};
