import {
  IconBeach,
  IconSend,
  IconSignature,
  IconUsersGroup,
  IconWorldWww,
} from "@tabler/icons-react";
import type { SliceSettingsContribution } from "@/features/settings-registry";

export const SLICE_SETTINGS: SliceSettingsContribution = {
  matchSlice: (sliceId) => sliceId === "webmail" || sliceId.startsWith("webmail_"),
  auxiliaryRoutes: [
    {
      id: "webmail-smtp",
      title: "Saída (SMTP Pessoal)",
      description: "Servidor SMTP pessoal global por usuário, segurança TLS e teste de envio.",
      href: "/mail/config/smtp",
      icon: IconSend,
    },
    {
      id: "webmail-contas",
      title: "Contas & Equipe",
      description: "Caixas pessoais/compartilhadas, permissões de membros, cotas e sincronização Stalwart.",
      href: "/mail/config/contas",
      icon: IconUsersGroup,
    },
    {
      id: "webmail-dominios",
      title: "Domínios & DKIM",
      description: "Provisionamento de domínios no Stalwart, registros DNS MX/SPF/DKIM/DMARC.",
      href: "/mail/config/dominios",
      icon: IconWorldWww,
    },
    {
      id: "webmail-assinaturas",
      title: "Assinaturas Corporativas",
      description: "Modelos por conta, assinatura individual do usuário e overrides em caixas da equipe.",
      href: "/mail/config/assinaturas",
      icon: IconSignature,
    },
    {
      id: "webmail-ferias",
      title: "Resposta Automática (Férias)",
      description: "Agendamento de ausência (Sieve/JMAP VacationResponse) por caixa de e-mail.",
      href: "/mail/config/ferias",
      icon: IconBeach,
    },
  ],
  paramPresets: [
    {
      key: "default_sync_interval_seconds",
      label: "Intervalo de atualização da Inbox (segundos)",
      description: "Frequência de consulta leve ao estado de não lidos do servidor Stalwart.",
      type: "number",
      defaultValue: 12,
    },
    {
      key: "append_signature_by_default",
      label: "Anexar assinatura automaticamente ao enviar",
      description: "Inclui a assinatura efetiva da conta ou do operador ao disparar novos e-mails.",
      type: "boolean",
      defaultValue: true,
    },
  ],
  relatedLinks: [
    {
      title: "Diretório Único de Pessoas",
      description: "Contatos, clientes e colaboradores sincronizados no autocomplete de destinatários.",
      href: "/pes/todas",
    },
    {
      title: "Hub Arquivos — Módulo E-mail",
      description: "Anexos salvos sob demanda a partir das threads corporativas.",
      href: "/arq/modulos?module=email",
    },
  ],
};
