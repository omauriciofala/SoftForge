import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["projects"],
  auxiliaryLists: [
    {
      paramKey: "task_categories",
      title: "Categorias & Etiquetas",
      description: "Classificações auxiliares para organização de projetos e tarefas.",
      placeholder: "Nova categoria (ex: Infraestrutura, Comercial)...",
      unitLabel: "categorias",
      defaultItems: ["Produto", "Operações", "Comercial", "Infraestrutura"],
    },
  ],
  paramPresets: [
    {
      key: "default_task_priority",
      label: "Prioridade Padrão de Novas Tarefas",
      description: "Valor inicial ao criar tarefas rápidas (low, medium, high, urgent).",
      type: "text",
      defaultValue: "medium",
    },
    {
      key: "require_project_description",
      label: "Exigir Descrição na Criação de Projeto",
      description: "Torna obrigatório o preenchimento de escopo ao criar projetos.",
      type: "boolean",
      defaultValue: false,
    },
  ],
};
