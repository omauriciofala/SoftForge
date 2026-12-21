import {
  IconBuildingBank,
  IconChartPie,
  IconFolders,
} from "@tabler/icons-react";
import type {
  AuxiliaryPageRouteLink,
  SliceSettingsContribution,
} from "@/features/settings-registry";

const FINANCAS_AUXILIARY_ROUTES: AuxiliaryPageRouteLink[] = [
  {
    id: "financas_accounts",
    title: "Cadastros de Contas",
    description: "Carteiras, bancos COMPE/ISPB e cartões de crédito",
    href: "/fin/contas",
    icon: IconBuildingBank,
  },
  {
    id: "financas_cost_centers",
    title: "Centro de Custos",
    description: "Estrutura de rateio e centros de resultado",
    href: "/fin/custos",
    icon: IconChartPie,
  },
  {
    id: "financas_categories",
    title: "Categorias Financeiras",
    description: "Plano de contas hierárquico (1.x Receitas e 2.x Despesas)",
    href: "/fin/categ",
    icon: IconFolders,
  },
];

export const SLICE_SETTINGS: SliceSettingsContribution[] = [
  {
    matchSlice: (sliceId) => sliceId.startsWith("financas_"),
    auxiliaryRoutes: FINANCAS_AUXILIARY_ROUTES,
  },
  {
    sliceIds: ["financas_overview"],
    relatedLinks: [
      {
        title: "Lançamentos",
        description: "Visão operacional unificada de receitas, despesas, transferências e recorrências.",
        href: "/fin/lancamentos",
      },
      {
        title: "Fluxo de Caixa",
        description: "Projeção consolidada, realizada e prevista.",
        href: "/fin/fluxo",
      },
      {
        title: "Extrato",
        description: "Razão linha a linha e transferências entre contas.",
        href: "/fin/extrato",
      },
      {
        title: "Contas a Pagar",
        description: "Despesas, fornecedores e baixas parciais/totais.",
        href: "/fin/pagar",
      },
      {
        title: "Contas a Receber",
        description: "Receitas, clientes e liquidações.",
        href: "/fin/receber",
      },
    ],
  },
  {
    sliceIds: ["financas_entries"],
    relatedLinks: [
      {
        title: "Visão Geral",
        description: "Resumo de contas a receber, a pagar, saldos e gráficos.",
        href: "/fin/inicio",
      },
      {
        title: "Fluxo de Caixa",
        description: "Projeção consolidada, realizada e prevista.",
        href: "/fin/fluxo",
      },
      {
        title: "Extrato",
        description: "Razão linha a linha e transferências entre contas.",
        href: "/fin/extrato",
      },
      {
        title: "Contas a Pagar",
        description: "Despesas, fornecedores e baixas parciais/totais.",
        href: "/fin/pagar",
      },
      {
        title: "Contas a Receber",
        description: "Receitas, clientes e liquidações.",
        href: "/fin/receber",
      },
    ],
  },
  {
    sliceIds: ["financas_cash_flow"],
    relatedLinks: [
      {
        title: "Extrato",
        description: "Razão linha a linha e transferências entre contas.",
        href: "/fin/extrato",
      },
      {
        title: "Contas a Pagar",
        description: "Despesas, fornecedores e baixas parciais/totais.",
        href: "/fin/pagar",
      },
      {
        title: "Contas a Receber",
        description: "Receitas, clientes e liquidações.",
        href: "/fin/receber",
      },
    ],
  },
  {
    sliceIds: ["financas_statement"],
    relatedLinks: [
      {
        title: "Fluxo de Caixa",
        description: "Projeção consolidada, realizada e prevista.",
        href: "/fin/fluxo",
      },
      {
        title: "Contas a Pagar",
        description: "Despesas e compromissos financeiros.",
        href: "/fin/pagar",
      },
      {
        title: "Contas a Receber",
        description: "Recebíveis e cobranças de clientes.",
        href: "/fin/receber",
      },
    ],
  },
  {
    sliceIds: ["financas_payables"],
    relatedLinks: [
      {
        title: "Fluxo de Caixa",
        description: "Impacto projetado e realizado das saídas no caixa.",
        href: "/fin/fluxo",
      },
      {
        title: "Extrato",
        description: "Conferir baixas efetivadas e saldo acumulado.",
        href: "/fin/extrato",
      },
    ],
  },
  {
    sliceIds: ["financas_receivables"],
    relatedLinks: [
      {
        title: "Fluxo de Caixa",
        description: "Impacto projetado e realizado das entradas no caixa.",
        href: "/fin/fluxo",
      },
      {
        title: "Extrato",
        description: "Conferir recebimentos efetivados e saldo acumulado.",
        href: "/fin/extrato",
      },
    ],
  },
  {
    sliceIds: ["financas_accounts"],
    relatedLinks: [
      {
        title: "Fluxo de Caixa",
        description: "Voltar para a visão consolidada de caixa.",
        href: "/fin/fluxo",
      },
      {
        title: "Extrato",
        description: "Ver movimentações e transferências por carteira.",
        href: "/fin/extrato",
      },
    ],
  },
  {
    sliceIds: ["financas_cost_centers"],
    relatedLinks: [
      {
        title: "Fluxo de Caixa",
        description: "Filtrar fluxo de caixa por centro de resultado.",
        href: "/fin/fluxo",
      },
      {
        title: "Contas a Pagar",
        description: "Alocar despesas por centro de custo.",
        href: "/fin/pagar",
      },
    ],
  },
  {
    sliceIds: ["financas_categories"],
    relatedLinks: [
      {
        title: "Fluxo de Caixa",
        description: "Filtrar fluxo de caixa por natureza financeira.",
        href: "/fin/fluxo",
      },
      {
        title: "Contas a Pagar",
        description: "Classificar títulos no plano de contas.",
        href: "/fin/pagar",
      },
    ],
  },
  {
    sliceIds: ["pessoas_clientes"],
    relatedLinks: [
      {
        title: "Contas a Receber (Finanças)",
        description: "Recebíveis vinculados à carteira de clientes.",
        href: "/fin/receber",
      },
    ],
  },
  {
    sliceIds: ["pessoas_fornecedores"],
    relatedLinks: [
      {
        title: "Contas a Pagar (Finanças)",
        description: "Despesas e compromissos com fornecedores.",
        href: "/fin/pagar",
      },
    ],
  },
];
