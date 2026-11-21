import { IconTerminal2 } from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "terminal",
  appId: "agentico",
  slug: "console",
  aliases: [
    "terminal",
    "bash",
    "servidor",
    "containers",
    "infra",
    "host-bash",
    "docker",
    "pty",
    "shell",
    "sessoes",
    "hermes-terminal",
  ],
  label: "Console",
  icon: IconTerminal2,
  category: "addon",
  order: 30,
  showInSidebar: true,
  sidebarSection: "Operação",
  customShellLayout: true,
};
