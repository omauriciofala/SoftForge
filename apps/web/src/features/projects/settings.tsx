import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["projects"],
  auxiliaryLists: [
    {
      paramKey: "project_stacks",
      title: "Stacks & Padrões Técnicos",
      description: "Sugestões de stacks utilizadas nos projetos de código e produto.",
      placeholder: "Nova stack (ex: FastAPI + React + PostgreSQL)...",
      unitLabel: "stacks",
      defaultItems: [
        "FastAPI + React + PostgreSQL",
        "Python + Worker + Redis",
        "Go + PostgreSQL",
        "Infra / Docker Swarm",
      ],
    },
  ],
  paramPresets: [
    {
      key: "default_dev_root_prefix",
      label: "Prefixo Padrão de Diretório DEV",
      description: "Base sugerida ao preencher automaticamente diretórios DEV a partir do domínio.",
      type: "text",
      defaultValue: "/var/www/dev-",
    },
    {
      key: "require_project_domain",
      label: "Exigir Domínio ou Descrição no Cadastro",
      description: "Recomenda o preenchimento de domínio para vínculo automático com DevTasks.",
      type: "boolean",
      defaultValue: false,
    },
  ],
};
