import { IconPlugConnected } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "mcp",
  appId: "agentico",
  slug: "mcp",
  aliases: ["mcp-server", "servidor-mcp", "model-context-protocol"],
  label: "Servidor MCP",
  icon: IconPlugConnected,
  category: "addon",
  order: 20,
  showInSidebar: true,
  sidebarSection: "Plataforma IA",
};
