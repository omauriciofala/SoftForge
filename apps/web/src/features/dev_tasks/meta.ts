import {
  IconAlertTriangle,
  IconCircleCheck,
  IconEyeCheck,
  IconFileText,
  IconListCheck,
  IconMessages,
  IconPencil,
  IconPlayerPlay,
} from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const DEV_TASKS_SUB_NAV: SubNavGroup[] = [
  {
    id: "status-tarefa",
    label: "Estágios",
    items: [
      { id: "todas", title: "Todas", icon: IconListCheck },
      { id: "abertas", title: "Abertas", icon: IconPencil },
      { id: "entrevista", title: "Entrevista", icon: IconMessages },
      { id: "plano", title: "Plano", icon: IconFileText },
      { id: "execucao", title: "Execução", icon: IconPlayerPlay },
      { id: "homologacao", title: "Homologação", icon: IconEyeCheck },
      { id: "concluidas", title: "Concluídas", icon: IconCircleCheck },
      { id: "bloqueadas", title: "Bloqueadas", icon: IconAlertTriangle },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "dev_tasks",
  appId: "agentico",
  slug: "tarefas",
  aliases: ["tarefas-ia", "dev_tasks", "dev-tasks", "agent-tasks"],
  label: "Tarefas de IA",
  icon: IconListCheck,
  category: "addon",
  order: 2,
  showInSidebar: true,
  sidebarSection: "Orquestração",
  subNavSearchPlaceholder: "Filtrar estágio...",
  subNav: DEV_TASKS_SUB_NAV,
};
