import React, { useCallback, useEffect, useState } from "react";
import {
  IconAdjustmentsHorizontal,
  IconArrowDown,
  IconArrowRight,
  IconArrowUp,
  IconArrowsLeftRight,
  IconBoxMultiple,
  IconBuildingBank,
  IconBuildingWarehouse,
  IconCategory,
  IconChartPie,
  IconCheck,
  IconChevronRight,
  IconClipboardList,
  IconCopy,
  IconEdit,
  IconExternalLink,
  IconFolders,
  IconLayoutKanban,
  IconListDetails,
  IconLock,
  IconPlugConnected,
  IconPlus,
  IconRefresh,
  IconScale,
  IconServer,
  IconSettings,
  IconShieldCheck,
  IconSparkles,
  IconTrash,
  IconUsers,
  IconX,
} from "@tabler/icons-react";
import { AXIOS_INSTANCE } from "@/lib/api-client";
import { useRouter } from "@/core/router";
import { useWorkspaces } from "@/features/workspaces/WorkspaceContext";
import { Button } from "./button";
import { ClearableInput } from "./clearable-input";
import { Switch } from "./switch";

export interface SlicePermissionFlags {
  view: boolean;
  create: boolean;
  edit: boolean;
  delete: boolean;
  manage: boolean;
}

export interface SliceRolePermissionEntry {
  role_key: string;
  role_name: string;
  base_role: "owner" | "admin" | "member" | "viewer";
  is_system: boolean;
  permissions: SlicePermissionFlags;
}

export interface PipelineStageConfigItem {
  id: string;
  label: string;
  dotClass: string;
  kind?: "open" | "won" | "lost";
}

export interface SimpleCatalogOption {
  value: string;
  label: string;
}

export interface WorkspaceSliceSettingsData {
  workspace_id: string;
  slice_id: string;
  is_enabled: boolean;
  audit_mutations: boolean;
  emit_webhooks: boolean;
  custom_params: Record<string, any>;
  role_permissions: SliceRolePermissionEntry[];
}

export const DEFAULT_PIPELINE_STAGES: PipelineStageConfigItem[] = [
  { id: "novo", label: "Novo Lead", dotClass: "bg-sky-500", kind: "open" },
  { id: "qualificado", label: "Qualificado", dotClass: "bg-indigo-500", kind: "open" },
  { id: "agendado", label: "Agendado", dotClass: "bg-violet-500", kind: "open" },
  { id: "proposta", label: "Proposta", dotClass: "bg-amber-500", kind: "open" },
  { id: "ganho", label: "Ganho", dotClass: "bg-emerald-500", kind: "won" },
  { id: "perdido", label: "Perdido", dotClass: "bg-rose-500", kind: "lost" },
];

export const DEFAULT_PIPELINE_SOURCES: SimpleCatalogOption[] = [
  { value: "anuncio", label: "Anúncio (Meta CTWA)" },
  { value: "organico", label: "Orgânico" },
  { value: "referido", label: "Indicação / Referido" },
  { value: "conocido", label: "Relacionamento" },
  { value: "otro", label: "Outro" },
];

export const DEFAULT_LOSS_REASONS: string[] = [
  "Preço / Orçamento",
  "Sem retorno do contato",
  "Fechou com concorrente",
  "Fora de perfil / Sem interesse",
  "Adiado para outro momento",
];

const STAGE_DOT_PALETTE: { label: string; dotClass: string }[] = [
  { label: "Azul", dotClass: "bg-sky-500" },
  { label: "Índigo", dotClass: "bg-indigo-500" },
  { label: "Violeta", dotClass: "bg-violet-500" },
  { label: "Âmbar", dotClass: "bg-amber-500" },
  { label: "Verde", dotClass: "bg-emerald-500" },
  { label: "Rosa", dotClass: "bg-rose-500" },
];

interface AuxiliaryStringListDefinition {
  paramKey: string;
  title: string;
  description: string;
  placeholder: string;
  unitLabel: string;
  defaultItems: string[];
}

const SLICE_AUXILIARY_LISTS: Record<string, AuxiliaryStringListDefinition[]> = {
  conversa_pipeline: [
    {
      paramKey: "loss_reasons",
      title: "Motivos de Perda",
      description: "Justificativas padronizadas ao marcar um lead como Perdido.",
      placeholder: "Novo motivo de perda (ex: Sem orçamento)...",
      unitLabel: "motivos",
      defaultItems: DEFAULT_LOSS_REASONS,
    },
  ],
  conversa_inbox: [
    {
      paramKey: "quick_replies",
      title: "Respostas Rápidas (Atalhos)",
      description: "Mensagens prontas de saudação e atendimento para a Caixa de Entrada.",
      placeholder: "Nova resposta rápida...",
      unitLabel: "atalhos",
      defaultItems: [
        "Olá! Como posso ajudar você hoje?",
        "Vou verificar essa informação e já retorno.",
        "Perfeito! Seu atendimento foi registrado.",
      ],
    },
  ],
  conversa_bookings: [
    {
      paramKey: "specialists",
      title: "Especialistas & Profissionais",
      description: "Profissionais disponíveis para alocação de agenda e validação anti-conflito.",
      placeholder: "Nome do especialista (ex: Dra. Ana Ribeiro)...",
      unitLabel: "especialistas",
      defaultItems: ["Especialista Principal", "Consultor Comercial"],
    },
    {
      paramKey: "service_types",
      title: "Tipos de Serviço / Atendimento",
      description: "Modelos rápidos de títulos de compromissos para agendamento.",
      placeholder: "Novo tipo de serviço (ex: Avaliação Inicial)...",
      unitLabel: "serviços",
      defaultItems: ["Avaliação Inicial", "Reunião de Diagnóstico", "Retorno / Follow-up"],
    },
  ],
  conversa_contacts: [
    {
      paramKey: "ficha_fields",
      title: "Campos Padrão da Ficha",
      description: "Atributos sugeridos para qualificação do contato na Ficha JSONB.",
      placeholder: "Nova chave da ficha (ex: interesse, cidade)...",
      unitLabel: "campos",
      defaultItems: ["interesse", "orcamento", "prazo", "cidade"],
    },
  ],
  projects: [
    {
      paramKey: "task_categories",
      title: "Categorias & Etiquetas",
      description: "Classificações auxiliares para organização de projetos e tarefas.",
      placeholder: "Nova categoria (ex: Infraestrutura, Comercial)...",
      unitLabel: "categorias",
      defaultItems: ["Produto", "Operações", "Comercial", "Infraestrutura"],
    },
  ],
};

interface RelatedModuleCardLink {
  title: string;
  description: string;
  href: string;
}

const SLICE_RELATED_LINKS: Record<string, RelatedModuleCardLink[]> = {
  conversa_inbox: [
    {
      title: "Canais & Modelos HSM (24h)",
      description: "Gerenciar conexão WhatsApp e templates aprovados.",
      href: "/app/conversa/canais",
    },
    {
      title: "Contatos Omnichannel",
      description: "Base unificada de contatos e Fichas de Qualificação.",
      href: "/app/conversa/contatos",
    },
    {
      title: "Pipeline de Vendas (Kanban)",
      description: "Acompanhar oportunidades vinculadas aos atendimentos.",
      href: "/app/conversa/pipeline",
    },
  ],
  conversa_groups: [
    {
      title: "Instâncias de WhatsApp",
      description: "Sincronizar grupos (@g.us) e verificar QR Code.",
      href: "/app/conversa/canais/instancias",
    },
    {
      title: "Caixa de Entrada 1:1",
      description: "Ir para o atendimento individual omnichannel.",
      href: "/app/conversa/caixa-de-entrada",
    },
  ],
  conversa_pipeline: [
    {
      title: "Contatos Omnichannel",
      description: "Gerenciar base de clientes e Fichas vinculadas aos Leads.",
      href: "/app/conversa/contatos",
    },
    {
      title: "Caixa de Entrada (Atendimento)",
      description: "Abrir conversas ativas 1:1 com os clientes do funil.",
      href: "/app/conversa/caixa-de-entrada",
    },
    {
      title: "Resultados & Funil Meta CAPI",
      description: "Inspecionar conversão por etapa e eventos ctwa_clid.",
      href: "/app/conversa/resultados",
    },
  ],
  conversa_bookings: [
    {
      title: "Pipeline de Vendas (Kanban)",
      description: "Acompanhar oportunidades agendadas no funil comercial.",
      href: "/app/conversa/pipeline",
    },
    {
      title: "Agente de IA & Qualificação",
      description: "Configurar instruções de agendamento automático.",
      href: "/app/conversa/agente",
    },
  ],
  conversa_contacts: [
    {
      title: "Pipeline de Vendas (Kanban)",
      description: "Visualizar oportunidades abertas para os contatos.",
      href: "/app/conversa/pipeline",
    },
    {
      title: "Caixa de Entrada",
      description: "Iniciar ou retomar conversas com contatos.",
      href: "/app/conversa/caixa-de-entrada",
    },
  ],
  financas_cash_flow: [
    {
      title: "Extrato",
      description: "Razão linha a linha e transferências entre contas.",
      href: "/app/financas/extrato",
    },
    {
      title: "Contas a Pagar",
      description: "Despesas, fornecedores e baixas parciais/totais.",
      href: "/app/financas/contas-a-pagar",
    },
    {
      title: "Contas a Receber",
      description: "Receitas, clientes e liquidações.",
      href: "/app/financas/contas-a-receber",
    },
  ],
  financas_statement: [
    {
      title: "Fluxo de Caixa",
      description: "Projeção consolidada, realizada e prevista.",
      href: "/app/financas/fluxo-de-caixa",
    },
    {
      title: "Contas a Pagar",
      description: "Despesas e compromissos financeiros.",
      href: "/app/financas/contas-a-pagar",
    },
    {
      title: "Contas a Receber",
      description: "Recebíveis e cobranças de clientes.",
      href: "/app/financas/contas-a-receber",
    },
  ],
  financas_payables: [
    {
      title: "Fluxo de Caixa",
      description: "Impacto projetado e realizado das saídas no caixa.",
      href: "/app/financas/fluxo-de-caixa",
    },
    {
      title: "Extrato",
      description: "Conferir baixas efetivadas e saldo acumulado.",
      href: "/app/financas/extrato",
    },
  ],
  financas_receivables: [
    {
      title: "Fluxo de Caixa",
      description: "Impacto projetado e realizado das entradas no caixa.",
      href: "/app/financas/fluxo-de-caixa",
    },
    {
      title: "Extrato",
      description: "Conferir recebimentos efetivados e saldo acumulado.",
      href: "/app/financas/extrato",
    },
  ],
  financas_accounts: [
    {
      title: "Fluxo de Caixa",
      description: "Voltar para a visão consolidada de caixa.",
      href: "/app/financas/fluxo-de-caixa",
    },
    {
      title: "Extrato",
      description: "Ver movimentações e transferências por carteira.",
      href: "/app/financas/extrato",
    },
  ],
  financas_cost_centers: [
    {
      title: "Fluxo de Caixa",
      description: "Filtrar fluxo de caixa por centro de resultado.",
      href: "/app/financas/fluxo-de-caixa",
    },
    {
      title: "Contas a Pagar",
      description: "Alocar despesas por centro de custo.",
      href: "/app/financas/contas-a-pagar",
    },
  ],
  financas_categories: [
    {
      title: "Fluxo de Caixa",
      description: "Filtrar fluxo de caixa por natureza financeira.",
      href: "/app/financas/fluxo-de-caixa",
    },
    {
      title: "Contas a Pagar",
      description: "Classificar títulos no plano de contas.",
      href: "/app/financas/contas-a-pagar",
    },
  ],
  pessoas_todas: [
    {
      title: "Clientes",
      description: "Carteira de clientes sincronizada com Contas a Receber.",
      href: "/app/pessoas/clientes",
    },
    {
      title: "Fornecedores",
      description: "Fornecedores homologados em Contas a Pagar.",
      href: "/app/pessoas/fornecedores",
    },
    {
      title: "Colaboradores",
      description: "Equipe interna, engenheiros e técnicos.",
      href: "/app/pessoas/colaboradores",
    },
  ],
  pessoas_clientes: [
    {
      title: "Todas as Pessoas",
      description: "Visão consolidada do Cadastro Único PF / PJ.",
      href: "/app/pessoas/todas",
    },
    {
      title: "Contas a Receber (Finanças)",
      description: "Recebíveis vinculados à carteira de clientes.",
      href: "/app/financas/contas-a-receber",
    },
    {
      title: "Contatos Omnichannel (Conversa)",
      description: "Atendimentos e fichas vinculadas no WhatsApp.",
      href: "/app/conversa/contatos",
    },
  ],
  pessoas_fornecedores: [
    {
      title: "Todas as Pessoas",
      description: "Visão consolidada do Cadastro Único PF / PJ.",
      href: "/app/pessoas/todas",
    },
    {
      title: "Contas a Pagar (Finanças)",
      description: "Despesas e compromissos com fornecedores.",
      href: "/app/financas/contas-a-pagar",
    },
  ],
  pessoas_colaboradores: [
    {
      title: "Todas as Pessoas",
      description: "Visão consolidada do Cadastro Único PF / PJ.",
      href: "/app/pessoas/todas",
    },
  ],
  pessoas_grupos: [
    {
      title: "Todas as Pessoas",
      description: "Voltar para o Cadastro Único de Pessoas PF / PJ.",
      href: "/app/pessoas/todas",
    },
    {
      title: "Clientes",
      description: "Segmentar clientes por grupo.",
      href: "/app/pessoas/clientes",
    },
  ],
};

interface AuxiliaryPageRouteLink {
  id: string;
  title: string;
  description: string;
  href: string;
  icon: React.ComponentType<any>;
}

const FINANCAS_AUXILIARY_ROUTES: AuxiliaryPageRouteLink[] = [
  {
    id: "financas_accounts",
    title: "Cadastros de Contas",
    description: "Carteiras, bancos COMPE/ISPB e cartões de crédito",
    href: "/app/financas/contas",
    icon: IconBuildingBank,
  },
  {
    id: "financas_cost_centers",
    title: "Centro de Custos",
    description: "Estrutura de rateio e centros de resultado",
    href: "/app/financas/centros-de-custo",
    icon: IconChartPie,
  },
  {
    id: "financas_categories",
    title: "Categorias Financeiras",
    description: "Plano de contas hierárquico (1.x Receitas e 2.x Despesas)",
    href: "/app/financas/categorias",
    icon: IconFolders,
  },
];

const PESSOAS_AUXILIARY_ROUTES: AuxiliaryPageRouteLink[] = [
  {
    id: "pessoas_grupos",
    title: "Grupos de Pessoas",
    description: "Segmentação N:N de clientes, fornecedores e colaboradores",
    href: "/app/pessoas/grupos",
    icon: IconUsers,
  },
];

const SUPRIMENTOS_AUXILIARY_ROUTES: AuxiliaryPageRouteLink[] = [
  {
    id: "suprimentos_depositos",
    title: "Depósitos Físicos",
    description: "P1 - Solicitante, P2 - Regional e P3 - Local Físico",
    href: "/app/suprimentos/depositos",
    icon: IconBuildingWarehouse,
  },
  {
    id: "suprimentos_departamentos",
    title: "Departamentos",
    description: "Setores de estoque e operação",
    href: "/app/suprimentos/departamentos",
    icon: IconFolders,
  },
  {
    id: "suprimentos_tipos_movimentacao",
    title: "Tipos de Movimentação",
    description: "Entrada, saída, transferência e ajuste",
    href: "/app/suprimentos/tipos-movimentacao",
    icon: IconArrowsLeftRight,
  },
  {
    id: "suprimentos_unidades",
    title: "Unidades de Medida",
    description: "Unidades de materiais e serviços",
    href: "/app/suprimentos/unidades",
    icon: IconScale,
  },
  {
    id: "suprimentos_aplicacoes",
    title: "Aplicações no App",
    description: "Materiais aplicados em campo",
    href: "/app/suprimentos/aplicacoes",
    icon: IconBoxMultiple,
  },
];

const TICKETS_AUXILIARY_ROUTES: AuxiliaryPageRouteLink[] = [
  {
    id: "tickets_segmentos",
    title: "Segmentos & Categorias",
    description: "Segmentos B2B, B2C, Backbone, FTTH, POP e metas de SLA",
    href: "/app/tickets/segmentos",
    icon: IconCategory,
  },
  {
    id: "tickets_status",
    title: "Status de Chamados & Campo (FSM)",
    description: "Etapas de chamados, tarefas e acionamentos de campo (Mobilizado -> Encerrado)",
    href: "/app/tickets/status",
    icon: IconShieldCheck,
  },
  {
    id: "tickets_templates",
    title: "Templates de Tarefas & Prompts",
    description: "Modelos operacionais de BackOffice, prompts e checklists técnicos",
    href: "/app/tickets/templates-tarefas",
    icon: IconClipboardList,
  },
  {
    id: "tickets_canais_sla",
    title: "Canais, SLA & Importação OFS",
    description: "Canais de entrada (WhatsApp, NOC, Portal) e importação em lote OFS",
    href: "/app/tickets/canais-sla",
    icon: IconPlugConnected,
  },
];

interface SliceParamPresetField {
  key: string;
  label: string;
  description: string;
  type: "boolean" | "text" | "number";
  defaultValue: boolean | string | number;
}

function getDefaultServerRepositoryPath(): string {
  if (typeof window !== "undefined" && window.location?.hostname) {
    const host = window.location.hostname.trim().toLowerCase();
    if (host && host !== "localhost" && host !== "127.0.0.1") {
      return `/var/repo/${host}/uploads`;
    }
  }
  return "/var/repo/dev-softforge.redepronta.com/uploads";
}

export function getDefaultTerminalCwd(): string {
  if (typeof window !== "undefined" && window.location?.hostname) {
    const host = window.location.hostname.trim().toLowerCase();
    if (host && host !== "localhost" && host !== "127.0.0.1") {
      return `/var/www/${host}`;
    }
  }
  return "/var/www/dev-softforge.redepronta.com";
}

const TERMINAL_SLICE_PRESET_FIELDS: SliceParamPresetField[] = [
  {
    key: "default_cwd",
    label: "Diretório Padrão de Inicialização (cwd)",
    description:
      "Diretório físico no host (agy1) onde este terminal inicia por padrão ao abrir o menu.",
    type: "text",
    defaultValue: getDefaultTerminalCwd(),
  },
];

const AGY_SLICE_PRESET_FIELDS: SliceParamPresetField[] = [
  ...TERMINAL_SLICE_PRESET_FIELDS,
  {
    key: "skip_permissions",
    label: "Iniciar com 'agy --dangerously-skip-permissions'",
    description:
      "Aprova automaticamente execuções de ferramentas na sessão interativa do Antigravity CLI.",
    type: "boolean",
    defaultValue: true,
  },
];

const STORAGE_SLICE_PRESET_FIELDS: SliceParamPresetField[] = [
  {
    key: "server_repository_path",
    label: "Caminho Absoluto do Repositório no Servidor",
    description:
      "Diretório físico no host (agy1) onde os arquivos e anexos deste módulo são persistidos.",
    type: "text",
    defaultValue: getDefaultServerRepositoryPath(),
  },
  {
    key: "max_upload_size_mb",
    label: "Limite Máximo por Arquivo (MB)",
    description: "Tamanho máximo permitido para upload de anexos neste Workspace.",
    type: "number",
    defaultValue: 50,
  },
];

const SLICE_PARAM_PRESETS: Record<string, SliceParamPresetField[]> = {
  ai_chat: [
    {
      key: "allow_personal_api_key_override",
      label: "Permitir Chave de API Individual por Usuário",
      description: "Autoriza membros a configurarem chave própria sobrescrevendo a global.",
      type: "boolean",
      defaultValue: true,
    },
    {
      key: "default_rag_enabled",
      label: "Ativar Consulta RAG por Padrão",
      description: "Inicia o seletor de Base de Conhecimento ativo em novas conversas.",
      type: "boolean",
      defaultValue: true,
    },
  ],
  projects: [
    {
      key: "default_task_priority",
      label: "Prioridade Padrão de Novas Tarefas",
      description: "Valor inicial ao criar tarefas rápidas (low, medium, high, urgent).",
      type: "text",
      defaultValue: "medium",
    },
    {
      key: "require_project_description",
      label: "Exigir Descrição na Criação de Projeto",
      description: "Torna obrigatório o preenchimento de escopo ao criar projetos.",
      type: "boolean",
      defaultValue: false,
    },
  ],
  dev_tasks: [
    {
      key: "require_verification_command",
      label: "Exigir Comando de Verificação (Guardrail)",
      description: "Exige comando verify.py/pytest antes de concluir tarefas de agentes.",
      type: "boolean",
      defaultValue: true,
    },
  ],
  knowledge: [
    {
      key: "chunk_size_tokens",
      label: "Tamanho Padrão de Chunk RAG (Tokens)",
      description: "Quantidade de tokens por fragmento indexado no pgvector.",
      type: "number",
      defaultValue: 512,
    },
  ],
  whatsapp: [
    {
      key: "auto_archive_media",
      label: "Arquivar Mídias Automaticamente em /var/repo",
      description: "Persiste anexos e áudios recebidos no repositório do Workspace.",
      type: "boolean",
      defaultValue: true,
    },
  ],
  billing: [
    {
      key: "pix_expiration_minutes",
      label: "Expiração do QR Code Pix (Minutos)",
      description: "Tempo de validade padrão para cobranças Pix geradas no Workspace.",
      type: "number",
      defaultValue: 60,
    },
  ],
  audit: [
    {
      key: "retention_days",
      label: "Período de Retenção de Logs (Dias)",
      description: "Tempo de preservação das trilhas de auditoria do tenant.",
      type: "number",
      defaultValue: 365,
    },
  ],
  webhooks: [
    {
      key: "max_retry_attempts",
      label: "Máximo de Tentativas de Reenvio (Retries)",
      description: "Número de retentativas automáticas em caso de falha HTTP 5xx.",
      type: "number",
      defaultValue: 3,
    },
  ],
  apikeys: [
    {
      key: "default_expiration_days",
      label: "Validade Padrão de Novas Chaves (Dias)",
      description: "Prazo sugerido para rotação de chaves M2M do Workspace.",
      type: "number",
      defaultValue: 90,
    },
  ],
  members: [
    {
      key: "invite_expiration_days",
      label: "Validade Padrão de Convites (Dias)",
      description: "Prazo de expiração dos links de convite enviados por e-mail.",
      type: "number",
      defaultValue: 7,
    },
    {
      key: "default_invite_role",
      label: "Papel Inicial Padrão em Novos Convites",
      description: "Cargo sugerido ao abrir o formulário de convite (member, viewer, admin).",
      type: "text",
      defaultValue: "member",
    },
  ],
  storage: STORAGE_SLICE_PRESET_FIELDS,
  arquivos_inicio: STORAGE_SLICE_PRESET_FIELDS,
  arquivos_pessoais: STORAGE_SLICE_PRESET_FIELDS,
  arquivos_repo: STORAGE_SLICE_PRESET_FIELDS,
  arquivos_modulos: STORAGE_SLICE_PRESET_FIELDS,
  arquivos_links: STORAGE_SLICE_PRESET_FIELDS,
  arquivos_lixeira: STORAGE_SLICE_PRESET_FIELDS,
  terminal: TERMINAL_SLICE_PRESET_FIELDS,
  terminal_hermes: TERMINAL_SLICE_PRESET_FIELDS,
  terminal_agy: AGY_SLICE_PRESET_FIELDS,
  terminal_comandos: TERMINAL_SLICE_PRESET_FIELDS,
  terminal_perfis: TERMINAL_SLICE_PRESET_FIELDS,
};

function slugifyIdentifier(raw: string): string {
  return raw
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

type ActiveModalType =
  | null
  | { kind: "pipeline_stages" }
  | { kind: "lead_sources" }
  | { kind: "aux_list"; def: AuxiliaryStringListDefinition }
  | { kind: "custom_slot" }
  | { kind: "parameters" }
  | { kind: "permissions" };

export interface SliceSettingsDrawerProps {
  open?: boolean;
  isOpen?: boolean;
  onClose: () => void;
  sliceId: string;
  sliceLabel: string;
  sliceSlug: string;
  customSlot?: React.ReactNode;
}

export const SliceSettingsDrawer: React.FC<SliceSettingsDrawerProps> = ({
  open: openProp,
  isOpen,
  onClose,
  sliceId,
  sliceLabel,
  sliceSlug,
  customSlot,
}) => {
  const open = openProp ?? isOpen ?? false;
  const { activeWorkspace } = useWorkspaces();
  const { navigate } = useRouter();

  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; text: string } | null>(
    null
  );

  // Qual Modal Central está aberto a partir do clique em um card do Drawer de Operações
  const [activeModal, setActiveModal] = useState<ActiveModalType>(null);

  const [isEnabled, setIsEnabled] = useState(true);
  const [auditMutations, setAuditMutations] = useState(true);
  const [emitWebhooks, setEmitWebhooks] = useState(true);
  const [customParams, setCustomParams] = useState<Record<string, any>>({});
  const [rolePermissions, setRolePermissions] = useState<SliceRolePermissionEntry[]>([]);

  // Estados temporários dos Modais Centrais de Cadastro Auxiliar
  const [newStageLabel, setNewStageLabel] = useState("");
  const [newStageColor, setNewStageColor] = useState("bg-sky-500");
  const [newStageKind, setNewStageKind] = useState<"open" | "won" | "lost">("open");
  const [newSourceLabel, setNewSourceLabel] = useState("");
  const [auxInputs, setAuxInputs] = useState<Record<string, string>>({});

  const loadSettings = useCallback(async () => {
    if (!activeWorkspace || !sliceId) return;
    setLoading(true);
    setFeedback(null);
    try {
      const res = await AXIOS_INSTANCE.get<WorkspaceSliceSettingsData>(
        `/api/v1/workspaces/${activeWorkspace.id}/slices/${sliceId}/settings`
      );
      const data = res.data;
      setIsEnabled(data.is_enabled);
      setAuditMutations(data.audit_mutations);
      setEmitWebhooks(data.emit_webhooks);

      const presets = SLICE_PARAM_PRESETS[sliceId] || [];
      const mergedParams: Record<string, any> = { ...(data.custom_params || {}) };
      for (const p of presets) {
        if (mergedParams[p.key] === undefined) {
          mergedParams[p.key] = p.defaultValue;
        }
      }
      if (sliceId === "conversa_pipeline") {
        if (!Array.isArray(mergedParams.pipeline_stages) || mergedParams.pipeline_stages.length === 0) {
          mergedParams.pipeline_stages = DEFAULT_PIPELINE_STAGES;
        }
        if (!Array.isArray(mergedParams.lead_sources) || mergedParams.lead_sources.length === 0) {
          mergedParams.lead_sources = DEFAULT_PIPELINE_SOURCES;
        }
      }
      const auxDefs = SLICE_AUXILIARY_LISTS[sliceId] || [];
      for (const def of auxDefs) {
        if (!Array.isArray(mergedParams[def.paramKey])) {
          mergedParams[def.paramKey] = def.defaultItems;
        }
      }

      setCustomParams(mergedParams);
      setRolePermissions(data.role_permissions || []);
    } catch (err) {
      console.error("Erro ao carregar configurações do slice:", err);
      setFeedback({
        type: "error",
        text: "Não foi possível carregar as informações deste módulo.",
      });
    } finally {
      setLoading(false);
    }
  }, [activeWorkspace, sliceId]);

  useEffect(() => {
    if (open) {
      loadSettings();
    } else {
      setActiveModal(null);
    }
  }, [open, loadSettings]);

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (activeModal) {
          setActiveModal(null);
        } else {
          onClose();
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, activeModal, onClose]);

  if (!open || !activeWorkspace) return null;

  const handleTogglePermission = (
    roleKey: string,
    permKey: keyof SlicePermissionFlags
  ) => {
    if (roleKey === "owner") return;
    setRolePermissions((prev) =>
      prev.map((entry) => {
        if (entry.role_key !== roleKey) return entry;
        const nextVal = !entry.permissions[permKey];
        const nextPerms = { ...entry.permissions, [permKey]: nextVal };
        if (nextVal && permKey !== "view") {
          nextPerms.view = true;
        }
        if (!nextVal && permKey === "view") {
          nextPerms.create = false;
          nextPerms.edit = false;
          nextPerms.delete = false;
          nextPerms.manage = false;
        }
        return {
          ...entry,
          permissions: nextPerms,
        };
      })
    );
  };

  const pipelineStages: PipelineStageConfigItem[] = Array.isArray(customParams.pipeline_stages)
    ? customParams.pipeline_stages
    : DEFAULT_PIPELINE_STAGES;

  const leadSources: SimpleCatalogOption[] = Array.isArray(customParams.lead_sources)
    ? customParams.lead_sources
    : DEFAULT_PIPELINE_SOURCES;

  const handleAddPipelineStage = () => {
    const label = newStageLabel.trim();
    if (!label) return;
    const idBase = slugifyIdentifier(label) || `etapa_${Date.now()}`;
    const uniqueId = pipelineStages.some((s) => s.id === idBase)
      ? `${idBase}_${pipelineStages.length + 1}`
      : idBase;
    const nextStages: PipelineStageConfigItem[] = [
      ...pipelineStages,
      {
        id: uniqueId,
        label,
        dotClass: newStageColor,
        kind: newStageKind,
      },
    ];
    setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
    setNewStageLabel("");
  };

  const handleRenamePipelineStage = (stageId: string, nextLabel: string) => {
    const nextStages = pipelineStages.map((s) =>
      s.id === stageId ? { ...s, label: nextLabel } : s
    );
    setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
  };

  const handleMovePipelineStage = (index: number, direction: -1 | 1) => {
    const targetIndex = index + direction;
    if (targetIndex < 0 || targetIndex >= pipelineStages.length) return;
    const nextStages = [...pipelineStages];
    const temp = nextStages[index];
    nextStages[index] = nextStages[targetIndex];
    nextStages[targetIndex] = temp;
    setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
  };

  const handleDeletePipelineStage = (stageId: string) => {
    if (pipelineStages.length <= 1) return;
    const nextStages = pipelineStages.filter((s) => s.id !== stageId);
    setCustomParams((prev) => ({ ...prev, pipeline_stages: nextStages }));
  };

  const handleAddLeadSource = () => {
    const label = newSourceLabel.trim();
    if (!label) return;
    const val = slugifyIdentifier(label) || `origem_${Date.now()}`;
    if (leadSources.some((s) => s.value === val)) return;
    const nextSources = [...leadSources, { value: val, label }];
    setCustomParams((prev) => ({ ...prev, lead_sources: nextSources }));
    setNewSourceLabel("");
  };

  const handleDeleteLeadSource = (val: string) => {
    if (leadSources.length <= 1) return;
    const nextSources = leadSources.filter((s) => s.value !== val);
    setCustomParams((prev) => ({ ...prev, lead_sources: nextSources }));
  };

  const handleAddAuxItem = (paramKey: string, currentList: string[]) => {
    const raw = (auxInputs[paramKey] || "").trim();
    if (!raw || currentList.includes(raw)) return;
    setCustomParams((prev) => ({
      ...prev,
      [paramKey]: [...currentList, raw],
    }));
    setAuxInputs((prev) => ({ ...prev, [paramKey]: "" }));
  };

  const handleRemoveAuxItem = (paramKey: string, currentList: string[], item: string) => {
    setCustomParams((prev) => ({
      ...prev,
      [paramKey]: currentList.filter((x) => x !== item),
    }));
  };

  const persistSettingsAndCloseModal = async (successMsg: string) => {
    if (!activeWorkspace) return;
    setSaving(true);
    setFeedback(null);
    try {
      const permsPayload: Record<string, SlicePermissionFlags> = {};
      for (const entry of rolePermissions) {
        if (entry.role_key !== "owner") {
          permsPayload[entry.role_key] = entry.permissions;
        }
      }

      const res = await AXIOS_INSTANCE.put<WorkspaceSliceSettingsData>(
        `/api/v1/workspaces/${activeWorkspace.id}/slices/${sliceId}/settings`,
        {
          is_enabled: isEnabled,
          audit_mutations: auditMutations,
          emit_webhooks: emitWebhooks,
          custom_params: customParams,
          role_permissions: permsPayload,
        }
      );

      setRolePermissions(res.data.role_permissions || []);
      setActiveModal(null);
      setFeedback({
        type: "success",
        text: successMsg,
      });

      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("softforge:slice-settings-updated", {
            detail: {
              sliceId,
              isEnabled: res.data.is_enabled,
              customParams: res.data.custom_params,
            },
          })
        );
      }
    } catch (err: unknown) {
      const axiosErr = err as { response?: { data?: { message?: string; detail?: string } } };
      setFeedback({
        type: "error",
        text:
          axiosErr?.response?.data?.message ||
          axiosErr?.response?.data?.detail ||
          "Erro ao salvar alterações do módulo.",
      });
    } finally {
      setSaving(false);
    }
  };

  const presetFields = SLICE_PARAM_PRESETS[sliceId] || [];
  const auxDefinitions = SLICE_AUXILIARY_LISTS[sliceId] || [];
  const relatedLinks: RelatedModuleCardLink[] = [
    ...(SLICE_RELATED_LINKS[sliceId] || []),
    {
      title: "Trilha de Auditoria",
      description: `Eventos registrados no módulo ${sliceLabel}.`,
      href: "/auditoria",
    },
    {
      title: "Matriz Global de Permissões",
      description: "Visão consolidada de cargos e acessos em /equipe/permissoes.",
      href: "/equipe/permissoes",
    },
  ];
  const activeRolesCount = rolePermissions.filter((r) => r.permissions.view).length;
  const isFinancasSlice = sliceId.startsWith("financas_");
  const isPessoasSlice = sliceId.startsWith("pessoas_");
  const isSuprimentosSlice = sliceId.startsWith("suprimentos_");
  const isTicketsSlice = sliceId.startsWith("tickets_");
  const isArquivosSlice = sliceId === "storage" || sliceId.startsWith("arquivos_");
  const isTerminalSlice = sliceId === "terminal" || sliceId.startsWith("terminal_");
  const resolvedTerminalDefaultCwd = String(
    customParams.default_cwd || getDefaultTerminalCwd()
  )
    .trim()
    .replace(/\/+$/, "");
  const resolvedServerRepoPath = String(
    customParams.server_repository_path || getDefaultServerRepositoryPath()
  )
    .trim()
    .replace(/\/+$/, "");
  const resolvedWorkspaceSlug = String(
    activeWorkspace.slug || activeWorkspace.id.slice(0, 8)
  )
    .trim()
    .toLowerCase();
  const resolvedWorkspaceRepoPath = `${resolvedServerRepoPath}/ws/${resolvedWorkspaceSlug}`;

  const handleCopyServerPath = async (value: string, label: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setFeedback({
        type: "success",
        text: `${label} copiado para a área de transferência.`,
      });
    } catch {
      setFeedback({
        type: "error",
        text: "Não foi possível copiar automaticamente.",
      });
    }
  };

  const hasAuxSection =
    isFinancasSlice ||
    isPessoasSlice ||
    isSuprimentosSlice ||
    isTicketsSlice ||
    sliceId === "conversa_pipeline" ||
    auxDefinitions.length > 0 ||
    Boolean(customSlot);

  return (
    <>
      {/* =====================================================================
          DRAWER LATERAL DIREITO: MENU DE CONTEXTO / PAINEL DE OPERAÇÕES
          (Sem inputs ou formulários embutidos; apenas Cards, Botões e Links)
         ===================================================================== */}
      <div
        role="dialog"
        aria-modal="true"
        aria-label={`Painel de Operações de ${sliceLabel}`}
        className="fixed inset-0 m-0 z-50 flex justify-end"
      >
        <div
          className="fixed inset-0 m-0 bg-black/50 backdrop-blur-xs transition-opacity animate-in fade-in-0 duration-150"
          onClick={onClose}
        />

        <aside className="relative z-10 w-full max-w-sm h-full bg-card text-card-foreground border-l border-border shadow-2xl flex flex-col animate-in slide-in-from-right duration-200">
          {/* Cabeçalho Enxuto do Painel de Operações */}
          <div className="p-4 border-b border-border bg-muted/20 shrink-0 space-y-1">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs">
                <span className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-primary/10 text-primary border border-primary/20">
                  <IconSettings size={14} stroke={2} />
                </span>
                <span className="font-mono font-bold uppercase tracking-wider text-primary text-[11px]">
                  Painel de Operações
                </span>
              </div>

              <div className="flex items-center gap-1">
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={loadSettings}
                  disabled={loading}
                  className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
                  title="Atualizar dados do módulo"
                >
                  <IconRefresh size={14} className={loading ? "animate-spin" : ""} />
                </Button>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={onClose}
                  className="h-7 w-7 p-0 text-muted-foreground hover:text-foreground"
                  title="Fechar Painel (ESC)"
                  aria-label="Fechar Painel"
                >
                  <IconX size={15} />
                </Button>
              </div>
            </div>

            <div className="flex items-baseline justify-between gap-2 pt-0.5">
              <h2 className="text-sm font-bold text-foreground truncate">{sliceLabel}</h2>
              <span className="font-mono text-[10px] text-muted-foreground shrink-0">
                /{sliceSlug}
              </span>
            </div>
            <p className="text-[11px] text-muted-foreground leading-relaxed">
              Acesse os cadastros auxiliares, permissões e atalhos operacionais deste módulo.
            </p>
          </div>

          {/* Lista de Operações, Cadastros Auxiliares e Links */}
          <div className="flex-1 overflow-y-auto p-4 space-y-5 text-xs">
            {feedback && (
              <div
                className={`rounded-md border px-3 py-2 text-xs flex items-center justify-between gap-2 ${
                  feedback.type === "success"
                    ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                    : "border-destructive/40 bg-destructive/10 text-destructive"
                }`}
              >
                <span>{feedback.text}</span>
                <button
                  type="button"
                  onClick={() => setFeedback(null)}
                  className="opacity-70 hover:opacity-100"
                >
                  <IconX size={13} />
                </button>
              </div>
            )}

            {/* BLOCO 0: REPOSITÓRIO FÍSICO NO SERVIDOR (MÓDULOS DE ARQUIVOS) */}
            {isArquivosSlice && (
              <div className="space-y-2">
                <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
                  <IconServer size={13} className="text-primary" />
                  <span>Repositório no Servidor (agy1)</span>
                </div>

                <div className="rounded-lg border border-border bg-background p-3 space-y-2.5 shadow-2xs">
                  <div className="space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-semibold text-foreground">
                        Caminho Absoluto do Repositório (Host)
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          handleCopyServerPath(resolvedServerRepoPath, "Caminho do repositório")
                        }
                        className="inline-flex items-center gap-1 text-[10px] font-medium text-primary hover:underline"
                        title="Copiar caminho absoluto no servidor"
                      >
                        <IconCopy size={12} />
                        <span>Copiar</span>
                      </button>
                    </div>
                    <div className="rounded border border-border/80 bg-muted/30 px-2 py-1.5 font-mono text-[11px] text-foreground break-all select-all">
                      {resolvedServerRepoPath}
                    </div>
                  </div>

                  <div className="space-y-1 pt-1 border-t border-border/60">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-semibold text-foreground">
                        Diretório Físico deste Workspace
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          handleCopyServerPath(
                            resolvedWorkspaceRepoPath,
                            "Diretório do Workspace"
                          )
                        }
                        className="inline-flex items-center gap-1 text-[10px] font-medium text-primary hover:underline"
                        title="Copiar diretório físico do Workspace"
                      >
                        <IconCopy size={12} />
                        <span>Copiar</span>
                      </button>
                    </div>
                    <div className="rounded border border-border/80 bg-muted/30 px-2 py-1.5 font-mono text-[11px] text-muted-foreground break-all select-all">
                      {resolvedWorkspaceRepoPath}
                    </div>
                  </div>

                  <div className="pt-1 flex items-center justify-between gap-2">
                    <span className="text-[10px] text-muted-foreground">
                      Sincronizado em /var/repo/
                    </span>
                    <button
                      type="button"
                      onClick={() => setActiveModal({ kind: "parameters" })}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-primary hover:underline"
                    >
                      <span>Alterar nos Parâmetros</span>
                      <IconChevronRight size={12} />
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* BLOCO 0-B: EDITOR DE PROMPT & DIRETÓRIO PADRÃO DO TERMINAL NO SERVIDOR (MÓDULOS DE TERMINAL) */}
            {isTerminalSlice && (
              <div className="space-y-2">
                <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
                  <IconSparkles size={13} className="text-primary" />
                  <span>Gestor & Curadoria de Prompts</span>
                </div>

                <button
                  type="button"
                  onClick={() => {
                    onClose();
                    window.dispatchEvent(
                      new CustomEvent("softforge:open-prompt-editor", {
                        detail: { sliceId },
                      })
                    );
                  }}
                  className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
                >
                  <div className="flex items-start gap-2.5 min-w-0">
                    <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                      <IconEdit size={16} />
                    </div>
                    <div className="min-w-0">
                      <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                        Editor de Prompt
                      </div>
                      <p className="text-[11px] text-muted-foreground leading-snug">
                        Redigir com conforto, curar estrutura, economizar tokens e usar prompts favoritos antes de inserir no terminal.
                      </p>
                    </div>
                  </div>
                  <IconChevronRight
                    size={15}
                    className="text-muted-foreground group-hover:text-primary shrink-0"
                  />
                </button>

                <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5 pt-1">
                  <IconServer size={13} className="text-primary" />
                  <span>Diretório Padrão no Servidor (agy1)</span>
                </div>

                <div className="rounded-lg border border-border bg-background p-3 space-y-2.5 shadow-2xs">
                  <div className="space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-semibold text-foreground">
                        Diretório de Inicialização (`default_cwd`)
                      </span>
                      <button
                        type="button"
                        onClick={() =>
                          handleCopyServerPath(
                            resolvedTerminalDefaultCwd,
                            "Diretório padrão do terminal"
                          )
                        }
                        className="inline-flex items-center gap-1 text-[10px] font-medium text-primary hover:underline"
                        title="Copiar diretório padrão no servidor"
                      >
                        <IconCopy size={12} />
                        <span>Copiar</span>
                      </button>
                    </div>
                    <div className="rounded border border-border/80 bg-muted/30 px-2 py-1.5 font-mono text-[11px] text-foreground break-all select-all">
                      {resolvedTerminalDefaultCwd}
                    </div>
                  </div>

                  {sliceId === "terminal_agy" && (
                    <div className="space-y-1 pt-1 border-t border-border/60">
                      <span className="text-[11px] font-semibold text-foreground block">
                        Comando de Inicialização do Agy
                      </span>
                      <div className="rounded border border-border/80 bg-muted/30 px-2 py-1.5 font-mono text-[11px] text-primary break-all select-all">
                        {customParams.skip_permissions !== false
                          ? "agy --dangerously-skip-permissions"
                          : "agy"}
                      </div>
                    </div>
                  )}

                  <div className="pt-1 flex items-center justify-between gap-2 border-t border-border/60">
                    <span className="text-[10px] text-muted-foreground">
                      Raiz do sistema SoftForge
                    </span>
                    <button
                      type="button"
                      onClick={() => setActiveModal({ kind: "parameters" })}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-primary hover:underline"
                    >
                      <span>Alterar nos Parâmetros</span>
                      <IconChevronRight size={12} />
                    </button>
                  </div>
                </div>
              </div>
            )}

            {/* BLOCO 1: CADASTROS AUXILIARES DO MÓDULO */}
            {hasAuxSection && (
              <div className="space-y-2">
                <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
                  <IconListDetails size={13} className="text-primary" />
                  <span>Cadastros Auxiliares</span>
                </div>

                <div className="space-y-2">
                  {isFinancasSlice &&
                    FINANCAS_AUXILIARY_ROUTES.map((item) => {
                      const ItemIcon = item.icon;
                      const isCurrentAux = sliceId === item.id;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            onClose();
                            navigate(item.href);
                          }}
                          className={`w-full text-left rounded-lg border p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs ${
                            isCurrentAux
                              ? "border-primary/50 bg-primary/5"
                              : "border-border bg-background hover:bg-muted/50 hover:border-primary/40"
                          }`}
                        >
                          <div className="flex items-start gap-2.5 min-w-0">
                            <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                              <ItemIcon size={16} />
                            </div>
                            <div className="min-w-0">
                              <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                                {item.title}
                              </div>
                              <p className="text-[11px] text-muted-foreground truncate">
                                {item.description}
                              </p>
                            </div>
                          </div>
                          <IconChevronRight
                            size={15}
                            className="text-muted-foreground group-hover:text-primary shrink-0"
                          />
                        </button>
                      );
                    })}

                  {isPessoasSlice &&
                    PESSOAS_AUXILIARY_ROUTES.map((item) => {
                      const ItemIcon = item.icon;
                      const isCurrentAux = sliceId === item.id;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            onClose();
                            navigate(item.href);
                          }}
                          className={`w-full text-left rounded-lg border p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs ${
                            isCurrentAux
                              ? "border-primary/50 bg-primary/5"
                              : "border-border bg-background hover:bg-muted/50 hover:border-primary/40"
                          }`}
                        >
                          <div className="flex items-start gap-2.5 min-w-0">
                            <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                              <ItemIcon size={16} />
                            </div>
                            <div className="min-w-0">
                              <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                                {item.title}
                              </div>
                              <p className="text-[11px] text-muted-foreground truncate">
                                {item.description}
                              </p>
                            </div>
                          </div>
                          <IconChevronRight
                            size={15}
                            className="text-muted-foreground group-hover:text-primary shrink-0"
                          />
                        </button>
                      );
                    })}

                  {isSuprimentosSlice &&
                    SUPRIMENTOS_AUXILIARY_ROUTES.map((item) => {
                      const ItemIcon = item.icon;
                      const isCurrentAux = sliceId === item.id;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            onClose();
                            navigate(item.href);
                          }}
                          className={`w-full text-left rounded-lg border p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs ${
                            isCurrentAux
                              ? "border-primary/50 bg-primary/5"
                              : "border-border bg-background hover:bg-muted/50 hover:border-primary/40"
                          }`}
                        >
                          <div className="flex items-start gap-2.5 min-w-0">
                            <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                              <ItemIcon size={16} />
                            </div>
                            <div className="min-w-0">
                              <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                                {item.title}
                              </div>
                              <p className="text-[11px] text-muted-foreground truncate">
                                {item.description}
                              </p>
                            </div>
                          </div>
                          <IconChevronRight
                            size={15}
                            className="text-muted-foreground group-hover:text-primary shrink-0"
                          />
                        </button>
                      );
                    })}

                  {isTicketsSlice &&
                    TICKETS_AUXILIARY_ROUTES.map((item) => {
                      const ItemIcon = item.icon;
                      const isCurrentAux = sliceId === item.id;
                      return (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => {
                            onClose();
                            navigate(item.href);
                          }}
                          className={`w-full text-left rounded-lg border p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs ${
                            isCurrentAux
                              ? "border-primary/50 bg-primary/5"
                              : "border-border bg-background hover:bg-muted/50 hover:border-primary/40"
                          }`}
                        >
                          <div className="flex items-start gap-2.5 min-w-0">
                            <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                              <ItemIcon size={16} />
                            </div>
                            <div className="min-w-0">
                              <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                                {item.title}
                              </div>
                              <p className="text-[11px] text-muted-foreground truncate">
                                {item.description}
                              </p>
                            </div>
                          </div>
                          <IconChevronRight
                            size={15}
                            className="text-muted-foreground group-hover:text-primary shrink-0"
                          />
                        </button>
                      );
                    })}

                  {sliceId === "conversa_pipeline" && (
                    <>
                      <button
                        type="button"
                        onClick={() => setActiveModal({ kind: "pipeline_stages" })}
                        className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
                      >
                        <div className="flex items-start gap-2.5 min-w-0">
                          <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                            <IconLayoutKanban size={16} />
                          </div>
                          <div className="min-w-0">
                            <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                              Etapas do Funil (Kanban)
                            </div>
                            <p className="text-[11px] text-muted-foreground truncate">
                              {pipelineStages.length} etapas configuradas no quadro
                            </p>
                          </div>
                        </div>
                        <IconChevronRight
                          size={15}
                          className="text-muted-foreground group-hover:text-primary shrink-0"
                        />
                      </button>

                      <button
                        type="button"
                        onClick={() => setActiveModal({ kind: "lead_sources" })}
                        className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
                      >
                        <div className="flex items-start gap-2.5 min-w-0">
                          <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                            <IconListDetails size={16} />
                          </div>
                          <div className="min-w-0">
                            <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                              Origens de Captação
                            </div>
                            <p className="text-[11px] text-muted-foreground truncate">
                              {leadSources.length} canais de aquisição de leads
                            </p>
                          </div>
                        </div>
                        <IconChevronRight
                          size={15}
                          className="text-muted-foreground group-hover:text-primary shrink-0"
                        />
                      </button>
                    </>
                  )}

                  {auxDefinitions.map((def) => {
                    const count = Array.isArray(customParams[def.paramKey])
                      ? customParams[def.paramKey].length
                      : def.defaultItems.length;
                    return (
                      <button
                        key={def.paramKey}
                        type="button"
                        onClick={() => setActiveModal({ kind: "aux_list", def })}
                        className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
                      >
                        <div className="flex items-start gap-2.5 min-w-0">
                          <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                            <IconListDetails size={16} />
                          </div>
                          <div className="min-w-0">
                            <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                              {def.title}
                            </div>
                            <p className="text-[11px] text-muted-foreground truncate">
                              {count} {def.unitLabel} cadastrados
                            </p>
                          </div>
                        </div>
                        <IconChevronRight
                          size={15}
                          className="text-muted-foreground group-hover:text-primary shrink-0"
                        />
                      </button>
                    );
                  })}

                  {customSlot && (
                    <button
                      type="button"
                      onClick={() => setActiveModal({ kind: "custom_slot" })}
                      className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
                    >
                      <div className="flex items-start gap-2.5 min-w-0">
                        <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                          <IconAdjustmentsHorizontal size={16} />
                        </div>
                        <div className="min-w-0">
                          <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                            Opções Específicas de {sliceLabel}
                          </div>
                          <p className="text-[11px] text-muted-foreground truncate">
                            Abrir configurações dedicadas do módulo
                          </p>
                        </div>
                      </div>
                      <IconChevronRight
                        size={15}
                        className="text-muted-foreground group-hover:text-primary shrink-0"
                      />
                    </button>
                  )}
                </div>
              </div>
            )}

            {/* BLOCO 2: CONFIGURAÇÕES & PERMISSÕES (ABREM MODAIS CENTRAIS) */}
            <div className="space-y-2 pt-2 border-t border-border/70">
              <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
                <IconShieldCheck size={13} className="text-primary" />
                <span>Governança & Permissões</span>
              </div>

              <div className="space-y-2">
                <button
                  type="button"
                  onClick={() => setActiveModal({ kind: "permissions" })}
                  className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
                >
                  <div className="flex items-start gap-2.5 min-w-0">
                    <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                      <IconUsers size={16} />
                    </div>
                    <div className="min-w-0">
                      <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                        Permissões de Acesso (RBAC)
                      </div>
                      <p className="text-[11px] text-muted-foreground truncate">
                        {activeRolesCount} de {rolePermissions.length} papéis com acesso ativo
                      </p>
                    </div>
                  </div>
                  <IconChevronRight
                    size={15}
                    className="text-muted-foreground group-hover:text-primary shrink-0"
                  />
                </button>

                <button
                  type="button"
                  onClick={() => setActiveModal({ kind: "parameters" })}
                  className="w-full text-left rounded-lg border border-border bg-background hover:bg-muted/50 hover:border-primary/40 p-3 transition-all flex items-center justify-between gap-3 group shadow-2xs"
                >
                  <div className="flex items-start gap-2.5 min-w-0">
                    <div className="h-8 w-8 rounded-md bg-primary/10 text-primary border border-primary/20 flex items-center justify-center shrink-0 mt-0.5">
                      <IconAdjustmentsHorizontal size={16} />
                    </div>
                    <div className="min-w-0">
                      <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                        Parâmetros & Visibilidade
                      </div>
                      <p className="text-[11px] text-muted-foreground truncate">
                        {isEnabled ? "Visível na Sidebar" : "Oculto na Sidebar"} ·{" "}
                        {auditMutations ? "Auditoria ativa" : "Sem auditoria"}
                      </p>
                    </div>
                  </div>
                  <IconChevronRight
                    size={15}
                    className="text-muted-foreground group-hover:text-primary shrink-0"
                  />
                </button>
              </div>
            </div>

            {/* BLOCO 3: LINKS RÁPIDOS & MÓDULOS RELACIONADOS */}
            <div className="space-y-2 pt-2 border-t border-border/70">
              <div className="font-bold uppercase tracking-wider text-[10px] text-muted-foreground flex items-center gap-1.5 px-0.5">
                <IconExternalLink size={13} className="text-primary" />
                <span>Links & Módulos Relacionados</span>
              </div>

              <div className="space-y-1.5">
                {relatedLinks.map((lnk) => (
                  <button
                    key={lnk.href + lnk.title}
                    type="button"
                    onClick={() => {
                      onClose();
                      navigate(lnk.href);
                    }}
                    className="w-full text-left rounded-lg border border-border/70 bg-muted/20 hover:bg-muted/50 hover:border-primary/40 px-3 py-2.5 transition-all flex items-center justify-between gap-2.5 group"
                  >
                    <div className="min-w-0">
                      <div className="font-semibold text-foreground group-hover:text-primary transition-colors truncate">
                        {lnk.title}
                      </div>
                      <div className="text-[11px] text-muted-foreground truncate">
                        {lnk.description}
                      </div>
                    </div>
                    <IconArrowRight
                      size={14}
                      className="text-muted-foreground group-hover:text-primary shrink-0"
                    />
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Rodapé Discreto do Menu de Contexto (Sem Botão Salvar) */}
          <div className="px-4 py-2.5 border-t border-border bg-muted/20 flex items-center justify-between text-[11px] text-muted-foreground shrink-0">
            <span className="font-mono">ESC para fechar</span>
            <button
              type="button"
              onClick={onClose}
              className="font-semibold text-foreground hover:text-primary transition-colors"
            >
              Fechar
            </button>
          </div>
        </aside>
      </div>

      {/* =====================================================================
          MODAL CENTRAL 1: ETAPAS DO FUNIL (KANBAN) — PIPELINE
         ===================================================================== */}
      {activeModal?.kind === "pipeline_stages" && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Gerenciar Etapas do Funil"
          className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setActiveModal(null)}
          />
          <div className="relative z-10 w-full max-w-lg rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-primary font-bold">
                  <IconLayoutKanban size={14} />
                  <span>Cadastro Auxiliar · Pipeline</span>
                </div>
                <h3 className="text-base font-bold text-foreground mt-0.5">
                  Etapas do Funil (Colunas do Kanban)
                </h3>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>

            <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto text-xs">
              <p className="text-muted-foreground">
                Adicione, renomeie ou reordene as etapas comerciais exibidas nas colunas do Kanban.
              </p>

              <div className="space-y-2">
                {pipelineStages.map((stg, idx) => (
                  <div
                    key={stg.id}
                    className="flex items-center gap-2 rounded-md border border-border bg-muted/20 px-2.5 py-1.5"
                  >
                    <span
                      className={`h-2.5 w-2.5 rounded-full shrink-0 ${stg.dotClass || "bg-sky-500"}`}
                    />
                    <input
                      type="text"
                      value={stg.label}
                      onChange={(e) => handleRenamePipelineStage(stg.id, e.target.value)}
                      className="flex-1 min-w-0 bg-transparent text-xs font-medium text-foreground focus:outline-none focus:ring-1 focus:ring-primary rounded px-1.5 py-0.5"
                      aria-label={`Nome da etapa ${stg.label}`}
                    />
                    <span className="font-mono text-[10px] text-muted-foreground shrink-0">
                      {stg.kind === "won"
                        ? "ganho"
                        : stg.kind === "lost"
                          ? "perdido"
                          : "aberto"}
                    </span>
                    <div className="flex items-center gap-0.5 shrink-0">
                      <button
                        type="button"
                        onClick={() => handleMovePipelineStage(idx, -1)}
                        disabled={idx === 0}
                        title="Subir etapa"
                        className="p-1 rounded text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-30"
                      >
                        <IconArrowUp size={13} />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleMovePipelineStage(idx, 1)}
                        disabled={idx === pipelineStages.length - 1}
                        title="Descer etapa"
                        className="p-1 rounded text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-30"
                      >
                        <IconArrowDown size={13} />
                      </button>
                      <button
                        type="button"
                        onClick={() => handleDeletePipelineStage(stg.id)}
                        disabled={pipelineStages.length <= 1}
                        title="Remover etapa"
                        className="p-1 rounded text-muted-foreground hover:text-destructive disabled:opacity-30"
                      >
                        <IconTrash size={13} />
                      </button>
                    </div>
                  </div>
                ))}
              </div>

              <div className="pt-3 border-t border-border space-y-2">
                <div className="text-[11px] font-semibold text-foreground">
                  Nova Etapa do Funil
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center">
                  <div className="sm:col-span-6">
                    <ClearableInput
                      placeholder="Nome (ex: Negociação)..."
                      value={newStageLabel}
                      onChange={(e) => setNewStageLabel(e.target.value)}
                      onClear={() => setNewStageLabel("")}
                      className="h-8 text-xs"
                    />
                  </div>
                  <div className="sm:col-span-3">
                    <select
                      value={newStageColor}
                      onChange={(e) => setNewStageColor(e.target.value)}
                      className="w-full h-8 rounded-md border border-border bg-background px-2 text-xs"
                      aria-label="Cor da etapa"
                    >
                      {STAGE_DOT_PALETTE.map((c) => (
                        <option key={c.dotClass} value={c.dotClass}>
                          {c.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="sm:col-span-3">
                    <select
                      value={newStageKind}
                      onChange={(e) =>
                        setNewStageKind(e.target.value as "open" | "won" | "lost")
                      }
                      className="w-full h-8 rounded-md border border-border bg-background px-2 text-xs"
                      aria-label="Tipo da etapa"
                    >
                      <option value="open">Em aberto</option>
                      <option value="won">Ganho</option>
                      <option value="lost">Perdido</option>
                    </select>
                  </div>
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleAddPipelineStage}
                  disabled={!newStageLabel.trim()}
                  className="w-full h-8 text-xs gap-1.5"
                >
                  <IconPlus size={14} />
                  <span>Adicionar Etapa</span>
                </Button>
              </div>
            </div>

            <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-8 text-xs"
              >
                Cancelar
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={saving}
                onClick={() =>
                  persistSettingsAndCloseModal("Etapas do funil atualizadas com sucesso!")
                }
                className="h-8 text-xs gap-1.5"
              >
                <IconCheck size={14} />
                <span>{saving ? "Salvando..." : "Salvar"}</span>
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* =====================================================================
          MODAL CENTRAL 2: ORIGENS DE CAPTAÇÃO DE LEAD — PIPELINE
         ===================================================================== */}
      {activeModal?.kind === "lead_sources" && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Gerenciar Origens de Captação"
          className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setActiveModal(null)}
          />
          <div className="relative z-10 w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-primary font-bold">
                  <IconListDetails size={14} />
                  <span>Cadastro Auxiliar · Pipeline</span>
                </div>
                <h3 className="text-base font-bold text-foreground mt-0.5">
                  Origens de Captação de Lead
                </h3>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>

            <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto text-xs">
              <p className="text-muted-foreground">
                Gerencie os canais de aquisição disponíveis ao cadastrar oportunidades no Pipeline.
              </p>

              <div className="divide-y divide-border/60 rounded-md border border-border bg-muted/15">
                {leadSources.map((src) => (
                  <div
                    key={src.value}
                    className="flex items-center justify-between px-3 py-2 text-xs"
                  >
                    <div>
                      <span className="font-medium text-foreground">{src.label}</span>{" "}
                      <span className="font-mono text-[10px] text-muted-foreground">
                        ({src.value})
                      </span>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDeleteLeadSource(src.value)}
                      disabled={leadSources.length <= 1}
                      className="text-muted-foreground hover:text-destructive p-1 disabled:opacity-30"
                      title="Remover origem"
                    >
                      <IconTrash size={13} />
                    </button>
                  </div>
                ))}
              </div>

              <div className="flex items-center gap-2 pt-2 border-t border-border">
                <div className="flex-1">
                  <ClearableInput
                    placeholder="Nova origem (ex: Google Meu Negócio)..."
                    value={newSourceLabel}
                    onChange={(e) => setNewSourceLabel(e.target.value)}
                    onClear={() => setNewSourceLabel("")}
                    className="h-8 text-xs"
                  />
                </div>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleAddLeadSource}
                  disabled={!newSourceLabel.trim()}
                  className="h-8 text-xs gap-1"
                >
                  <IconPlus size={14} />
                  <span>Adicionar</span>
                </Button>
              </div>
            </div>

            <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-8 text-xs"
              >
                Cancelar
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={saving}
                onClick={() =>
                  persistSettingsAndCloseModal("Origens de captação atualizadas com sucesso!")
                }
                className="h-8 text-xs gap-1.5"
              >
                <IconCheck size={14} />
                <span>{saving ? "Salvando..." : "Salvar"}</span>
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* =====================================================================
          MODAL CENTRAL 3: LISTA AUXILIAR GENÉRICA DO MÓDULO
         ===================================================================== */}
      {activeModal?.kind === "aux_list" && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={activeModal.def.title}
          className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setActiveModal(null)}
          />
          <div className="relative z-10 w-full max-w-md rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-primary font-bold">
                  <IconListDetails size={14} />
                  <span>Cadastro Auxiliar · {sliceLabel}</span>
                </div>
                <h3 className="text-base font-bold text-foreground mt-0.5">
                  {activeModal.def.title}
                </h3>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>

            {(() => {
              const def = activeModal.def;
              const list: string[] = Array.isArray(customParams[def.paramKey])
                ? customParams[def.paramKey]
                : def.defaultItems;
              const inputVal = auxInputs[def.paramKey] || "";

              return (
                <>
                  <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto text-xs">
                    <p className="text-muted-foreground">{def.description}</p>

                    <div className="divide-y divide-border/60 rounded-md border border-border bg-muted/15">
                      {list.length === 0 ? (
                        <div className="p-4 text-center text-muted-foreground">
                          Nenhum item cadastrado.
                        </div>
                      ) : (
                        list.map((item) => (
                          <div
                            key={item}
                            className="flex items-center justify-between px-3 py-2 text-xs"
                          >
                            <span className="font-medium text-foreground">{item}</span>
                            <button
                              type="button"
                              onClick={() => handleRemoveAuxItem(def.paramKey, list, item)}
                              className="text-muted-foreground hover:text-destructive p-1"
                              title="Remover item"
                            >
                              <IconTrash size={13} />
                            </button>
                          </div>
                        ))
                      )}
                    </div>

                    <div className="flex items-center gap-2 pt-2 border-t border-border">
                      <div className="flex-1">
                        <ClearableInput
                          placeholder={def.placeholder}
                          value={inputVal}
                          onChange={(e) =>
                            setAuxInputs((prev) => ({
                              ...prev,
                              [def.paramKey]: e.target.value,
                            }))
                          }
                          onClear={() =>
                            setAuxInputs((prev) => ({ ...prev, [def.paramKey]: "" }))
                          }
                          className="h-8 text-xs"
                        />
                      </div>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => handleAddAuxItem(def.paramKey, list)}
                        disabled={!inputVal.trim()}
                        className="h-8 text-xs gap-1"
                      >
                        <IconPlus size={14} />
                        <span>Adicionar</span>
                      </Button>
                    </div>
                  </div>

                  <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-end gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setActiveModal(null)}
                      className="h-8 text-xs"
                    >
                      Cancelar
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      disabled={saving}
                      onClick={() =>
                        persistSettingsAndCloseModal(`${def.title} atualizados com sucesso!`)
                      }
                      className="h-8 text-xs gap-1.5"
                    >
                      <IconCheck size={14} />
                      <span>{saving ? "Salvando..." : "Salvar"}</span>
                    </Button>
                  </div>
                </>
              );
            })()}
          </div>
        </div>
      )}

      {/* =====================================================================
          MODAL CENTRAL 4: PARÂMETROS OPERACIONAIS & VISIBILIDADE DO MÓDULO
         ===================================================================== */}
      {activeModal?.kind === "parameters" && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Parâmetros e Governança de ${sliceLabel}`}
          className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setActiveModal(null)}
          />
          <div className="relative z-10 w-full max-w-lg rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-1.5 text-[11px] font-mono uppercase tracking-wider text-primary font-bold">
                  <IconAdjustmentsHorizontal size={14} />
                  <span>Governança Operacional</span>
                </div>
                <h3 className="text-base font-bold text-foreground mt-0.5">
                  Parâmetros & Visibilidade — {sliceLabel}
                </h3>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>

            <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto text-xs">
              {presetFields.length > 0 && (
                <div className="rounded-lg border border-border bg-muted/15 p-3.5 space-y-3.5">
                  {presetFields.map((field) => {
                    const val =
                      customParams[field.key] !== undefined
                        ? customParams[field.key]
                        : field.defaultValue;

                    if (field.type === "boolean") {
                      return (
                        <div
                          key={field.key}
                          className="flex items-start justify-between gap-3"
                        >
                          <div className="space-y-0.5">
                            <div className="font-semibold text-foreground">{field.label}</div>
                            <div className="text-[11px] text-muted-foreground">
                              {field.description}
                            </div>
                          </div>
                          <Switch
                            checked={Boolean(val)}
                            onCheckedChange={(next) =>
                              setCustomParams((prev) => ({ ...prev, [field.key]: next }))
                            }
                          />
                        </div>
                      );
                    }

                    return (
                      <div key={field.key} className="space-y-1">
                        <label className="text-xs font-normal text-muted-foreground block">
                          {field.label}
                        </label>
                        <p className="text-[11px] text-muted-foreground">
                          {field.description}
                        </p>
                        <ClearableInput
                          value={String(val ?? "")}
                          onChange={(e) =>
                            setCustomParams((prev) => ({
                              ...prev,
                              [field.key]:
                                field.type === "number"
                                  ? Number(e.target.value) || 0
                                  : e.target.value,
                            }))
                          }
                          onClear={() =>
                            setCustomParams((prev) => ({
                              ...prev,
                              [field.key]: field.defaultValue,
                            }))
                          }
                          className="h-8 text-xs font-mono"
                        />
                      </div>
                    );
                  })}
                </div>
              )}

              <div className="rounded-lg border border-border bg-muted/15 p-3.5 space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div className="space-y-0.5">
                    <div className="font-semibold text-foreground">
                      Módulo Visível na Sidebar para a Equipe
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Quando desativado, o módulo fica oculto na navegação para não-Owners.
                    </div>
                  </div>
                  <Switch checked={isEnabled} onCheckedChange={setIsEnabled} />
                </div>

                <div className="border-t border-border pt-2.5 flex items-start justify-between gap-3">
                  <div className="space-y-0.5">
                    <div className="font-semibold text-foreground">
                      Auditoria Estrita de Mutações
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Registra eventos de escrita deste módulo em /auditoria.
                    </div>
                  </div>
                  <Switch checked={auditMutations} onCheckedChange={setAuditMutations} />
                </div>

                <div className="border-t border-border pt-2.5 flex items-start justify-between gap-3">
                  <div className="space-y-0.5">
                    <div className="font-semibold text-foreground">
                      Emissão de Eventos para Webhooks
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      Notifica integrações configuradas em /webhooks sobre ações neste módulo.
                    </div>
                  </div>
                  <Switch checked={emitWebhooks} onCheckedChange={setEmitWebhooks} />
                </div>
              </div>
            </div>

            <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-8 text-xs"
              >
                Cancelar
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={saving}
                onClick={() =>
                  persistSettingsAndCloseModal("Parâmetros do módulo atualizados com sucesso!")
                }
                className="h-8 text-xs gap-1.5"
              >
                <IconCheck size={14} />
                <span>{saving ? "Salvando..." : "Salvar"}</span>
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* =====================================================================
          MODAL CENTRAL 5: SLOT CUSTOMIZADO DO MÓDULO
         ===================================================================== */}
      {activeModal?.kind === "custom_slot" && customSlot && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Opções de ${sliceLabel}`}
          className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setActiveModal(null)}
          />
          <div className="relative z-10 w-full max-w-lg rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
              <h3 className="text-base font-bold text-foreground">
                Opções de {sliceLabel}
              </h3>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-7 w-7 p-0"
              >
                <IconX size={15} />
              </Button>
            </div>
            <div className="p-5 max-h-[70vh] overflow-y-auto text-xs">{customSlot}</div>
          </div>
        </div>
      )}

      {/* =====================================================================
          MODAL CENTRAL 6: MATRIZ DE PERMISSÕES DO MÓDULO (RBAC)
         ===================================================================== */}
      {activeModal?.kind === "permissions" && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={`Permissões RBAC do módulo ${sliceLabel}`}
          className="fixed inset-0 m-0 z-[60] flex items-center justify-center p-4"
        >
          <div
            className="fixed inset-0 m-0 bg-black/60 backdrop-blur-xs"
            onClick={() => setActiveModal(null)}
          />

          <div className="relative z-10 w-full max-w-2xl rounded-xl border border-border bg-card text-card-foreground shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
            <div className="p-4 border-b border-border bg-muted/20 flex items-center justify-between gap-3">
              <div>
                <div className="flex items-center gap-1.5 text-xs font-mono uppercase tracking-wider text-primary font-bold">
                  <IconUsers size={14} />
                  <span>Matriz de Permissões do Módulo (RBAC)</span>
                </div>
                <h3 className="text-base font-bold text-foreground mt-0.5">
                  {sliceLabel}{" "}
                  <span className="font-mono text-xs font-normal text-muted-foreground">
                    (/{sliceSlug})
                  </span>
                </h3>
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => {
                    setActiveModal(null);
                    onClose();
                    navigate("/equipe/permissoes");
                  }}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                >
                  <span>Abrir Matriz Global</span>
                  <IconExternalLink size={13} />
                </button>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => setActiveModal(null)}
                  className="h-7 w-7 p-0"
                >
                  <IconX size={15} />
                </Button>
              </div>
            </div>

            <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto">
              <p className="text-xs text-muted-foreground">
                Defina quais cargos do Workspace{" "}
                <strong className="text-foreground">{activeWorkspace.name}</strong> podem
                visualizar, criar, editar, excluir ou administrar registros em{" "}
                <strong className="text-foreground">{sliceLabel}</strong>.
              </p>

              <div className="rounded-lg border border-border bg-card overflow-hidden">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-border bg-muted/40 text-[10px] font-bold uppercase tracking-wider text-muted-foreground">
                      <th className="py-2.5 px-3">Papel / Cargo</th>
                      <th className="py-2.5 px-2 text-center">Ver</th>
                      <th className="py-2.5 px-2 text-center">Criar</th>
                      <th className="py-2.5 px-2 text-center">Editar</th>
                      <th className="py-2.5 px-2 text-center">Excluir</th>
                      <th className="py-2.5 px-2 text-center">Gerir</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border text-xs">
                    {rolePermissions.map((entry) => {
                      const isOwnerRole = entry.role_key === "owner";
                      return (
                        <tr
                          key={entry.role_key}
                          className="hover:bg-muted/25 transition-colors"
                        >
                          <td className="py-2.5 px-3">
                            <div className="font-semibold text-foreground flex items-center gap-1.5">
                              <span>{entry.role_name}</span>
                              {isOwnerRole && (
                                <IconLock
                                  size={12}
                                  className="text-muted-foreground"
                                  title="O papel Owner possui acesso total imutável"
                                />
                              )}
                            </div>
                            <div className="font-mono text-[10px] text-muted-foreground">
                              {entry.role_key} ·{" "}
                              {entry.is_system ? "Nativo" : `Base: ${entry.base_role}`}
                            </div>
                          </td>
                          {(
                            ["view", "create", "edit", "delete", "manage"] as Array<
                              keyof SlicePermissionFlags
                            >
                          ).map((permKey) => {
                            const checked = entry.permissions[permKey];
                            return (
                              <td key={permKey} className="py-2.5 px-2 text-center">
                                <input
                                  type="checkbox"
                                  checked={checked}
                                  disabled={isOwnerRole}
                                  onChange={() =>
                                    handleTogglePermission(entry.role_key, permKey)
                                  }
                                  aria-label={`${entry.role_name} - ${permKey}`}
                                  className="h-4 w-4 rounded border-border text-primary focus:ring-primary cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed accent-primary"
                                />
                              </td>
                            );
                          })}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="p-3.5 border-t border-border bg-muted/20 flex items-center justify-end gap-2">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setActiveModal(null)}
                className="h-8 text-xs"
              >
                Cancelar
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={saving}
                onClick={() =>
                  persistSettingsAndCloseModal("Permissões do módulo atualizadas com sucesso!")
                }
                className="h-8 text-xs gap-1.5"
              >
                <IconCheck size={14} />
                <span>{saving ? "Salvando..." : "Salvar"}</span>
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
