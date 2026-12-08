import { IconMail, IconPlugConnected } from "@tabler/icons-react";
import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  matchSlice: (sliceId) => sliceId === "toolbox" || sliceId.startsWith("toolbox_"),
  auxiliaryRoutes: [
    {
      id: "toolbox-importar-emails",
      title: "Importar E-mails",
      description: "Assistente web de migração de caixas Gmail, Google Workspace e IMAP para o Stalwart.",
      href: "/tools/importar-emails",
      icon: IconMail,
    },
    {
      id: "toolbox-conexoes",
      title: "Conexões & Google OAuth",
      description: "Credenciais salvas cifradas e configuração de Client ID/Secret do Google Workspace.",
      href: "/tools/conexoes",
      icon: IconPlugConnected,
    },
  ],
  relatedLinks: [
    {
      title: "Contas & Equipe (Webmail)",
      description: "Crie ou gerencie as caixas postais de destino antes de iniciar a importação.",
      href: "/mail/config/contas",
    },
    {
      title: "Domínios & DKIM (Webmail)",
      description: "Configure o domínio e consulte registros MX, SPF, DKIM e DMARC para o cutover.",
      href: "/mail/config/dominios",
    },
  ],
};
