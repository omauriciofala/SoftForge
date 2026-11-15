import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["webhooks"],
  paramPresets: [
    {
      key: "max_retry_attempts",
      label: "Máximo de Tentativas de Reenvio (Retries)",
      description: "Número de retentativas automáticas em caso de falha HTTP 5xx.",
      type: "number",
      defaultValue: 3,
    },
  ],
};
