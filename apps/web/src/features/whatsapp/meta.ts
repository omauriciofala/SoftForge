import {
  IconBrandFacebook,
  IconBrandGoogle,
  IconBrandInstagram,
  IconBrandWhatsapp,
  IconPlugConnected,
  IconServer,
  IconTemplate,
} from "@tabler/icons-react";
import type { FeatureMetadata } from "@/features/registry";

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "whatsapp",
  appId: "conversa",
  slug: "wpp",
  aliases: ["canais", "whatsapp", "channels", "conex", "conexoes", "meta-cloud"],
  label: "Canais",
  icon: IconPlugConnected,
  category: "addon",
  order: 90,
  showInSidebar: false,
  subNavSearchPlaceholder: "Filtrar canal ou plataforma...",
  subNav: [
    {
      id: "conexoes",
      label: "Omnichannel & Conexões",
      items: [
        {
          id: "instancias",
          title: "Visão Geral",
          summary: "Todas as conexões ativas de WhatsApp, Instagram, Facebook e Google",
          icon: IconServer,
        },
        {
          id: "whatsapp",
          title: "WhatsApp",
          summary: "Gateway QR Code (Whatsmeow) e WhatsApp Cloud API Oficial",
          icon: IconBrandWhatsapp,
        },
        {
          id: "instagram",
          title: "Instagram",
          summary: "Descoberta via Meta Graph API, Direct e Comentários",
          icon: IconBrandInstagram,
        },
        {
          id: "messenger",
          title: "Facebook Messenger",
          summary: "Páginas do Facebook, Messenger e Comentários",
          icon: IconBrandFacebook,
        },
        {
          id: "gbp",
          title: "Google Meu Negócio",
          summary: "Fichas OAuth2 e sincronização de avaliações (⭐)",
          icon: IconBrandGoogle,
        },
        {
          id: "templates",
          title: "Modelos HSM (24h)",
          summary: "Templates aprovados para envio fora da janela de 24h",
          icon: IconTemplate,
        },
      ],
    },
  ],
};
