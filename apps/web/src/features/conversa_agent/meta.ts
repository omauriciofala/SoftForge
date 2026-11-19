import {
  IconFlask,
  IconRobot,
  IconSparkles,
  IconWebhook,
} from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export const AGENT_SUB_NAV: SubNavGroup[] = [
  {
    id: "ia-e-lab",
    label: "Agente de IA & Lab",
    items: [
      {
        id: "perfil-prompts",
        title: "Perfil & Prompts",
        summary: "Persona, campos de qualificação e transbordo",
        icon: IconSparkles,
      },
      {
        id: "bot-api",
        title: "Cérebros Externos",
        summary: "Integração via Webhook HTTP (n8n, Dify, Flowise)",
        icon: IconWebhook,
      },
      {
        id: "laboratorio",
        title: "Laboratório (Lab)",
        summary: "Simulador de cenários com nota do Juiz de IA",
        icon: IconFlask,
      },
    ],
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "conversa_agent",
  appId: "conversa",
  slug: "agente",
  aliases: ["ia", "lab", "agent"],
  label: "Agente de IA",
  icon: IconRobot,
  category: "addon",
  order: 70,
  showInSidebar: false,
  subNavSearchPlaceholder: "Filtrar seção do agente...",
  subNav: AGENT_SUB_NAV,
};
