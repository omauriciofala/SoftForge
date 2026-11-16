import { IconInbox } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_inbox",
  appId: "conversa",
  slug: "caixa-de-entrada",
  aliases: ["inbox", "atendimento", "mensagens"],
  label: "Caixa de Entrada",
  icon: IconInbox,
  category: "addon",
  order: 10,
  showInSidebar: true,
  customShellLayout: true,
};
