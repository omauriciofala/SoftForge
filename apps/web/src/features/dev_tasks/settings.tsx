import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["dev_tasks"],
  paramPresets: [
    {
      key: "require_verification_command",
      label: "Exigir Comando de Verificação (Guardrail)",
      description: "Exige comando verify.py/pytest antes de concluir tarefas de agentes.",
      type: "boolean",
      defaultValue: true,
    },
  ],
};
