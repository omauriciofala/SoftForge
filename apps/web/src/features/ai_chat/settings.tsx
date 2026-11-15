import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["ai_chat"],
  paramPresets: [
    {
      key: "allow_personal_api_key_override",
      label: "Permitir Chave de API Individual por Usuário",
      description: "Autoriza membros a configurarem chave própria sobrescrevendo a global.",
      type: "boolean",
      defaultValue: true,
    },
    {
      key: "default_rag_enabled",
      label: "Ativar Consulta RAG por Padrão",
      description: "Inicia o seletor de Base de Conhecimento ativo em novas conversas.",
      type: "boolean",
      defaultValue: true,
    },
  ],
};
