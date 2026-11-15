import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  sliceIds: ["knowledge"],
  paramPresets: [
    {
      key: "chunk_size_tokens",
      label: "Tamanho Padrão de Chunk RAG (Tokens)",
      description: "Quantidade de tokens por fragmento indexado no pgvector.",
      type: "number",
      defaultValue: 512,
    },
  ],
};
