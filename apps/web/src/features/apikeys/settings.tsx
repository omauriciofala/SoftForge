import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["apikeys"],
  paramPresets: [
    {
      key: "default_expiration_days",
      label: "Validade Padrão de Novas Chaves (Dias)",
      description: "Prazo sugerido para rotação de chaves M2M do Workspace.",
      type: "number",
      defaultValue: 90,
    },
  ],
};
