import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["members"],
  paramPresets: [
    {
      key: "invite_expiration_days",
      label: "Validade Padrão de Convites (Dias)",
      description: "Prazo de expiração dos links de convite enviados por e-mail.",
      type: "number",
      defaultValue: 7,
    },
    {
      key: "default_invite_role",
      label: "Papel Inicial Padrão em Novos Convites",
      description: "Cargo sugerido ao abrir o formulário de convite (member, viewer, admin).",
      type: "text",
      defaultValue: "member",
    },
  ],
};
