import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["audit"],
  paramPresets: [
    {
      key: "retention_days",
      label: "Período de Retenção de Logs (Dias)",
      description: "Tempo de preservação das trilhas de auditoria do tenant.",
      type: "number",
      defaultValue: 365,
    },
  ],
};
