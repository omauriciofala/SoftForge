import { IconBuilding } from "@tabler/icons-react";

export const FEATURE_META = {
  id: "tenant_branding",
  appId: "core",
  slug: "empresa",
  aliases: ["tenant", "identidade", "personalizacao"],
  label: "Empresa",
  icon: IconBuilding,
  category: "core" as const,
  order: 105,
  showInSidebar: true,
};
