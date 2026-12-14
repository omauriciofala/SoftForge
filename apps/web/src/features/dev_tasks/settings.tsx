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
    {
      key: "auto_dispatch_enabled",
      label: "Despacho Automático via PTY (Kill Switch)",
      description:
        "Permite disparar agentes no PTY DEV automaticamente quando uma tarefa com auto_execute=true entra em 3. Plano.",
      type: "boolean",
      defaultValue: true,
    },
    {
      key: "auto_dispatch_default_timeout_minutes",
      label: "Timeout Padrão do Watchdog (minutos)",
      description:
        "Tempo máximo (5 a 240 min) antes que uma tarefa autônoma sem conclusão seja movida para Bloqueada.",
      type: "number",
      defaultValue: 30,
    },
  ],
};
