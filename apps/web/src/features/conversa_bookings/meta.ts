import {
  IconCalendarEvent,
  IconClock,
  IconPlugConnected,
} from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const BOOKINGS_SUB_NAV: SubNavGroup[] = [
  {
    id: "agenda-comercial",
    label: "Agenda Comercial",
    items: [
      {
        id: "compromissos",
        title: "Compromissos",
        summary: "Consultas, reuniões e visitas agendadas",
        icon: IconCalendarEvent,
      },
      {
        id: "disponibilidade",
        title: "Disponibilidade",
        summary: "Janelas de horário e proteção anti-conflito",
        icon: IconClock,
      },
      {
        id: "conectores",
        title: "Google & Outlook",
        summary: "Sincronização com agendas externas",
        icon: IconPlugConnected,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_bookings",
  appId: "conversa",
  slug: "agenda",
  aliases: ["bookings", "calendario"],
  label: "Agenda",
  icon: IconCalendarEvent,
  category: "addon",
  order: 60,
  showInSidebar: true,
  subNavSearchPlaceholder: "Filtrar seção da agenda...",
  subNav: BOOKINGS_SUB_NAV,
};
