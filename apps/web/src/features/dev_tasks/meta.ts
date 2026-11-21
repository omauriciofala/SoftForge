import {
  IconAlertTriangle,
  IconCircleCheck,
  IconClock,
  IconListCheck,
  IconPlayerPlay,
} from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const DEV_TASKS_SUB_NAV: SubNavGroup[] = [
  {
    id: "status-tarefa",
    label: "Status da Tarefa",
    items: [
      { id: "todas", title: "Todas", icon: IconListCheck },
      { id: "pendentes", title: "Pendentes", icon: IconClock },
      { id: "em-execucao", title: "Em Execução", icon: IconPlayerPlay },
      { id: "concluidas", title: "Concluídas", icon: IconCircleCheck },
      { id: "bloqueadas", title: "Bloqueadas / Falhas", icon: IconAlertTriangle },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "dev_tasks",
  appId: "agentico",
  slug: "tarefas",
  aliases: ["tarefas-ia", "dev_tasks", "dev-tasks", "agent-tasks"],
  label: "Tarefas",
  icon: IconListCheck,
  category: "addon",
  order: 5,
  showInSidebar: true,
  sidebarSection: "Orquestração",
  subNavSearchPlaceholder: "Filtrar status...",
  subNav: DEV_TASKS_SUB_NAV,
};
