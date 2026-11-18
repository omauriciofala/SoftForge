import { IconUsers } from "@tabler/icons-react";
import type {
  AuxiliaryPageRouteLink,
  SliceSettingsContribution,
} from "@/features/settings-registry";

const PESSOAS_AUXILIARY_ROUTES: AuxiliaryPageRouteLink[] = [
  {
    id: "pessoas_grupos",
    title: "Grupos de Pessoas",
    description: "Segmentação N:N de clientes, fornecedores e colaboradores",
    href: "/pes/grupos",
    icon: IconUsers,
  },
];

export const SLICE_SETTINGS: SliceSettingsContribution[] = [
  {
    matchSlice: (sliceId) => sliceId.startsWith("pessoas_"),
    auxiliaryRoutes: PESSOAS_AUXILIARY_ROUTES,
  },
  {
    sliceIds: ["pessoas_todas"],
    relatedLinks: [
      {
        title: "Clientes",
        description: "Carteira de clientes sincronizada com Contas a Receber.",
        href: "/pes/clientes",
      },
      {
        title: "Fornecedores",
        description: "Fornecedores homologados em Contas a Pagar.",
        href: "/pes/fornec",
      },
      {
        title: "Colaboradores",
        description: "Equipe interna, engenheiros e técnicos.",
        href: "/pes/colab",
      },
      {
        title: "Contatos",
        description: "Pessoas vinculadas a contatos do App Conversa.",
        href: "/pes/contatos",
      },
    ],
  },
  {
    sliceIds: [
      "pessoas_clientes",
      "pessoas_fornecedores",
      "pessoas_colaboradores",
      "pessoas_contatos",
    ],
    relatedLinks: [
      {
        title: "Todas as Pessoas",
        description: "Visão consolidada do Cadastro Único PF / PJ.",
        href: "/pes/todas",
      },
    ],
  },
  {
    sliceIds: ["pessoas_grupos"],
    relatedLinks: [
      {
        title: "Todas as Pessoas",
        description: "Voltar para o Cadastro Único de Pessoas PF / PJ.",
        href: "/pes/todas",
      },
      {
        title: "Clientes",
        description: "Segmentar clientes por grupo.",
        href: "/pes/clientes",
      },
    ],
  },
];
