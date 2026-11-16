import {
  IconCode,
  IconCpu,
  IconLogin,
  IconPalette,
  IconSquare,
  IconTypography,
} from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const APPEARANCE_SUB_NAV: SubNavGroup[] = [
  {
    id: "aparencia-sistema",
    label: "Aparência",
    items: [
      {
        id: "tema",
        title: "Temas",
        summary: "Seleção do tema e motor visual do workspace",
        icon: IconCpu,
      },
      {
        id: "cores",
        title: "Cores",
        summary: "Paleta principal e cor de destaque da marca",
        icon: IconPalette,
      },
      {
        id: "cantos",
        title: "Cantos & Bordas",
        summary: "Arredondamento de cards, botões e campos",
        icon: IconSquare,
      },
      {
        id: "tipografia",
        title: "Tipografia",
        summary: "Escala global e tamanho base das fontes",
        icon: IconTypography,
      },
      {
        id: "login",
        title: "Tela de Login",
        summary: "Slogan, capa de fundo, opções e pré-visualização",
        icon: IconLogin,
      },
      {
        id: "css",
        title: "CSS Personalizado",
        summary: "Folha de estilo complementar do workspace",
        icon: IconCode,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "themes",
  appId: "core",
  slug: "temas",
  aliases: ["aparencia", "themes", "cores"],
  label: "Aparência",
  icon: IconPalette,
  category: "core",
  order: 110,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção de aparência...",
  subNav: APPEARANCE_SUB_NAV,
};
