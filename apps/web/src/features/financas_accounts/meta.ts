import { IconBuildingBank } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "financas_accounts",
  appId: "financas",
  slug: "contas",
  aliases: ["accounts", "carteiras", "bancos", "cadastros-de-contas"],
  label: "Cadastros de Contas",
  icon: IconBuildingBank,
  category: "addon",
  order: 50,
  showInSidebar: false,
};
