import {
  IconCategory,
  IconClipboardList,
  IconListDetails,
  IconPlugConnected,
  IconShieldCheck,
} from "@tabler/icons-react";
import type {
  AuxiliaryPageRouteLink,
  SliceSettingsContribution,
} from "@/features/settings-registry";

const TICKETS_AUXILIARY_ROUTES: AuxiliaryPageRouteLink[] = [
  {
    id: "tickets_segmentos",
    title: "Segmentos",
    description: "Segmentos operacionais e metas de SLA",
    href: "/tkt/seg",
    icon: IconListDetails,
  },
  {
    id: "tickets_categorias",
    title: "Categorias / Tipos de Rede",
    description: "Tipos de rede (B2B, B2C, Backbone, FTTH, POP, P2P) vinculados aos segmentos",
    href: "/tkt/cat",
    icon: IconCategory,
  },
  {
    id: "tickets_status",
    title: "Status de Chamados & Campo (FSM)",
    description: "Etapas de chamados, tarefas e acionamentos de campo (Mobilizado -> Encerrado)",
    href: "/tkt/status",
    icon: IconShieldCheck,
  },
  {
    id: "tickets_templates",
    title: "Templates de Tarefas & Prompts",
    description: "Modelos operacionais de BackOffice, prompts e checklists técnicos",
    href: "/tkt/modelos",
    icon: IconClipboardList,
  },
  {
    id: "tickets_canais_sla",
    title: "Canais, SLA & Importação OFS",
    description: "Canais de entrada (WhatsApp, NOC, Portal) e importação em lote OFS",
    href: "/tkt/sla",
    icon: IconPlugConnected,
  },
];

export const SLICE_SETTINGS: SliceSettingsContribution = {
  matchSlice: (sliceId) => sliceId.startsWith("tickets_"),
  auxiliaryRoutes: TICKETS_AUXILIARY_ROUTES,
};
