import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["whatsapp"],
  paramPresets: [
    {
      key: "auto_archive_media",
      label: "Arquivar Mídias Automaticamente em /var/repo",
      description: "Persiste anexos e áudios recebidos no repositório do Workspace.",
      type: "boolean",
      defaultValue: true,
    },
  ],
};
