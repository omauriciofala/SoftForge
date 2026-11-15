import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["billing"],
  paramPresets: [
    {
      key: "pix_expiration_minutes",
      label: "Expiração do QR Code Pix (Minutos)",
      description: "Tempo de validade padrão para cobranças Pix geradas no Workspace.",
      type: "number",
      defaultValue: 60,
    },
  ],
};
