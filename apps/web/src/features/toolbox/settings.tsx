import { IconBuildingBank, IconMail, IconPlugConnected } from "@tabler/icons-react";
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
      id: "toolbox-conta-azul",
      title: "Conta Azul (API v2)",
      description: "Conexão direta, permissões granulares e importações assistidas para Pessoas e Finanças.",
      href: "/tools/conexoes/conta-azul",
      icon: IconBuildingBank,
    },
    {
      id: "toolbox-conexoes",
      title: "Central de Conexões & OAuth",
      description: "Credenciais salvas cifradas e configuração de Client ID/Secret (Google e Conta Azul).",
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
      title: "Contas Financeiras (Finanças)",
      description: "Confira as contas conciliadas após a importação do Conta Azul.",
      href: "/fin/contas",
    },
    {
      title: "Cadastro de Pessoas",
      description: "Visualize clientes e fornecedores importados e vinculados ao Financeiro.",
      href: "/pessoas/todas",
    },
  ],
};
