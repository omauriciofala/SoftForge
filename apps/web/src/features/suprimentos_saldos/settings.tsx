import {
  IconArrowsLeftRight,
  IconBoxMultiple,
  IconBuildingWarehouse,
  IconFolders,
  IconListDetails,
  IconScale,
} from "@tabler/icons-react";
import type {
  AuxiliaryPageRouteLink,
  SliceSettingsContribution,
} from "@/features/settings-registry";

const SUPRIMENTOS_AUXILIARY_ROUTES: AuxiliaryPageRouteLink[] = [
  {
    id: "suprimentos_depositos",
    title: "Depósitos Físicos",
    description: "P1 - Solicitante, P2 - Regional e P3 - Local Físico",
    href: "/sup/depositos",
    icon: IconBuildingWarehouse,
  },
  {
    id: "suprimentos_departamentos",
    title: "Departamentos",
    description: "Setores de estoque e operação",
    href: "/sup/setores",
    icon: IconFolders,
  },
  {
    id: "suprimentos_tipos_movimentacao",
    title: "Tipos de Movimentação",
    description: "Entrada, saída, transferência e ajuste",
    href: "/sup/tipos",
    icon: IconArrowsLeftRight,
  },
  {
    id: "suprimentos_tipos_justificativa",
    title: "Cadastro de Tipo de Justificativa",
    description: "Motivos de justificativa de faltas em inventário",
    href: "/sup/justificativas",
    icon: IconListDetails,
  },
  {
    id: "suprimentos_unidades",
    title: "Unidades de Medida",
    description: "Unidades de materiais e serviços",
    href: "/sup/unid",
    icon: IconScale,
  },
  {
    id: "suprimentos_aplicacoes",
    title: "Aplicações no App",
    description: "Materiais aplicados em campo",
    href: "/sup/apps",
    icon: IconBoxMultiple,
  },
];

export const SLICE_SETTINGS: SliceSettingsContribution[] = [
  {
    matchSlice: (sliceId) => sliceId.startsWith("suprimentos_"),
    auxiliaryRoutes: SUPRIMENTOS_AUXILIARY_ROUTES,
  },
  {
    sliceIds: ["suprimentos_tipos_justificativa"],
    relatedLinks: [
      {
        title: "Inventários",
        description: "Voltar para a listagem de inventários e 3. Justificar Faltas.",
        href: "/sup/inv",
      },
    ],
  },
];
