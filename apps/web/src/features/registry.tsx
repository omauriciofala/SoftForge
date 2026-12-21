import React from "react";
import {
  IconAddressBook,
  IconAlertOctagon,
  IconArchive,
  IconArrowsLeftRight,
  IconArrowDownLeft,
  IconArrowUpRight,
  IconBarcode,
  IconBell,
  IconBolt,
  IconBook2,
  IconBooks,
  IconBoxMultiple,
  IconBrain,
  IconBrandOpenai,
  IconBuilding,
  IconBuildingBank,
  IconBuildingStore,
  IconBuildingWarehouse,
  IconCalendarEvent,
  IconCar,
  IconCategory,
  IconChartBar,
  IconChartPie,
  IconClipboardList,
  IconClockCheck,
  IconCloud,
  IconCode,
  IconCodeAsterisk,
  IconCoins,
  IconCpu,
  IconCreditCard,
  IconDatabase,
  IconFileCheck,
  IconFilePencil,
  IconFiles,
  IconFileSpreadsheet,
  IconFolder,
  IconFolders,
  IconHome,
  IconIdBadge2,
  IconInbox,
  IconKey,
  IconLayout,
  IconLayoutKanban,
  IconListCheck,
  IconListDetails,
  IconMail,
  IconMessageCircle,
  IconMessageSearch,
  IconMessages,
  IconMountain,
  IconPackages,
  IconPalette,
  IconPlugConnected,
  IconPuzzle,
  IconReceipt,
  IconRobot,
  IconScale,
  IconSearch,
  IconSend,
  IconServer,
  IconSettings,
  IconShieldCheck,
  IconSourceCode,
  IconSparkles,
  IconStar,
  IconTemplate,
  IconTerminal2,
  IconTicket,
  IconTools,
  IconTrash,
  IconTruckDelivery,
  IconUser,
  IconUserCheck,
  IconUsers,
  IconUsersGroup,
  IconWebhook,
  IconMapPin,
  IconNews,
  IconShieldLock,
} from "@tabler/icons-react";
import { SWISS_DESIGN_SUB_NAV } from "./design_system/meta";

export interface SubNavItem {
  id: string;
  title: string;
  summary?: string;
  icon?: React.ComponentType<any>;
}

export interface SubNavGroup {
  id: string;
  label: string;
  items: SubNavItem[];
}

export interface AppMetadata {
  id: string;
  slug: string;
  aliases?: string[];
  label: string;
  subtitle: string;
  description: string;
  icon: React.ComponentType<any>;
  order: number;
  /** Quando false, o app fica oculto da grade 9-pontos e cards da Home, mas acessível via rodapé e busca Ctrl+K */
  showInLauncher?: boolean;
  /** Habilita o app para a experiência mobile enxuta (< 768px) */
  mobileReady?: boolean;
}

export interface RegisteredApp extends AppMetadata {
  defaultPath: string;
  features: RegisteredFeature[];
}

export interface MobileNavConfig {
  order: number;
  label?: string;
}

export interface FeatureMetadata {
  id: string;
  appId?: string;
  slug: string;
  aliases?: string[];
  label: string;
  icon: React.ComponentType<any>;
  exportName: string;
  category: "core" | "addon";
  order: number;
  showInSidebar?: boolean;
  sidebarSection?: string;
  customShellLayout?: boolean;
  allowedRoles?: Array<"owner" | "admin" | "member" | "viewer">;
  subNav?: SubNavGroup[];
  subNavSearchPlaceholder?: string;
  mobileReady?: boolean;
  mobileNav?: MobileNavConfig;
  omitDefaultSubNavSlug?: boolean;
}

export interface RegisteredFeature extends FeatureMetadata {
  appId: string;
  Component: React.ComponentType;
}

export interface SidebarNavSection {
  id: string;
  label?: string;
  items: RegisteredFeature[];
}

export function groupSidebarNavItems(
  items: RegisteredFeature[]
): SidebarNavSection[] {
  if (items.length === 0) return [];
  const hasAnyNamedSection = items.some((item) => Boolean(item.sidebarSection?.trim()));
  if (!hasAnyNamedSection) {
    return [{ id: "__default__", items }];
  }
  const sectionsByKey = new Map<string, SidebarNavSection>();
  for (const item of items) {
    const cleanLabel = item.sidebarSection?.trim();
    const key = cleanLabel ? `sec:${cleanLabel.toLowerCase()}` : "__ungrouped__";
    let group = sectionsByKey.get(key);
    if (!group) {
      group = {
        id: key,
        label: cleanLabel || (sectionsByKey.size > 0 ? "Outros" : undefined),
        items: [],
      };
      sectionsByKey.set(key, group);
    }
    group.items.push(item);
  }
  return Array.from(sectionsByKey.values());
}

/**
 * Catálogo declarativo de Aplicativos do Sistema (Nível 1 — AppLauncher).
 * Um App agrupa múltiplos Slices (Nível 2 — Sidebar do App) e abre em rota curta
 * (`/<app.slug>/<slice.slug>`, ou `/<slice.slug>` para o App `core`, mantendo `/app/...` como alias).
 */
export const APP_CATALOG: Record<string, AppMetadata> = {
  home: {
    id: "home",
    slug: "home",
    aliases: ["startpage", "launchpad"],
    label: "Home",
    subtitle: "Início & Assistente IA",
    description: "Startpage do sistema, busca rápida de aplicativos e Assistente de Inteligência Artificial.",
    icon: IconHome,
    order: 0,
  },
  core: {
    id: "core",
    slug: "",
    aliases: ["core", "softforge", "plataforma", "hub", "admin"],
    label: "SoftForge",
    subtitle: "Plataforma & Governança",
    description: "Gestão central da plataforma, cobrança, auditoria, APIs, temas e infraestrutura.",
    icon: IconBolt,
    order: 1,
  },
  conversa: {
    id: "conversa",
    slug: "crm",
    aliases: ["conversa", "conversas", "conversa-crm", "vocero"],
    label: "Conversa",
    subtitle: "CRM & Atendimento",
    description: "Caixa de entrada omnichannel, WhatsApp, Social, Pipeline Kanban e Agente IA.",
    icon: IconMessages,
    order: 2,
    mobileReady: true,
  },
  email: {
    id: "email",
    slug: "mail",
    aliases: ["email", "e-mail", "webmail", "correio"],
    label: "E-mail",
    subtitle: "Webmail Corporativo & JMAP",
    description: "Webmail corporativo nativo com múltiplas contas pessoais/equipe, JMAP direto, DKIM e vínculos com Pessoas e Arquivos.",
    icon: IconMail,
    order: 3,
    mobileReady: true,
  },
  financas: {
    id: "financas",
    slug: "fin",
    aliases: ["financas", "fi", "financeiro", "gestao-financeira", "caixa"],
    label: "Finanças",
    subtitle: "Gestão Financeira & Caixa",
    description: "Fluxo de Caixa, Extrato de Movimentações, Contas a Pagar/Receber, Carteiras, Centros de Custo e Categorias.",
    icon: IconCoins,
    order: 4,
  },
  pessoas: {
    id: "pessoas",
    slug: "pes",
    aliases: ["pessoas", "in", "persons", "cadastro-unico"],
    label: "Pessoas",
    subtitle: "Cadastro Único PF / PJ & Usuários",
    description: "Base mestra unificada de Pessoas Físicas e Jurídicas, Clientes, Fornecedores, Colaboradores, Usuários & RBAC e Grupos.",
    icon: IconUsers,
    order: 5,
  },
  suprimentos: {
    id: "suprimentos",
    slug: "sup",
    aliases: ["suprimentos", "st", "almoxarifado", "wms", "stock"],
    label: "Suprimentos",
    subtitle: "Estoque, Almoxarifado & WMS",
    description: "Saldos por depósito, movimentações, inventários, seriais, catálogos de materiais/serviços e auditoria de RAM.",
    icon: IconPackages,
    order: 6,
  },
  tickets: {
    id: "tickets",
    slug: "tkt",
    aliases: ["tickets", "om", "fss", "operacao"],
    label: "Tickets",
    subtitle: "Chamados, Tarefas & Acionamentos",
    description: "Central de Operação & Manutenção: Chamados (OM), Tarefas de BackOffice e Acionamentos de Campo (FSM).",
    icon: IconTicket,
    order: 7,
  },
  arquivos: {
    id: "arquivos",
    slug: "arq",
    aliases: ["arquivos", "files", "filebrowser", "drive", "pastas", "storage-app"],
    label: "Arquivos",
    subtitle: "Cofre Central de Arquivos & Mídias",
    description: "Repositório único de arquivos e mídias do ecossistema, sincronização Google Drive (60d), vínculos por sistema e pastas opcionais.",
    icon: IconFolders,
    order: 8,
  },
  docs: {
    id: "docs",
    slug: "doc",
    aliases: ["docs", "documentacao", "documentos", "wiki", "bookstack"],
    label: "Docs",
    subtitle: "Estantes, Livros & Manual Dev",
    description:
      "Base de conhecimento corporativa (Estantes, Livros, Capítulos e Páginas Markdown) e Manual do Desenvolvedor.",
    icon: IconBook2,
    order: 8.5,
  },
  toolbox: {
    id: "toolbox",
    slug: "tools",
    aliases: ["toolbox", "ferramentas", "utilitarios", "migracao", "conta-azul", "brasilapi", "cnpj", "cep"],
    label: "ToolBox",
    subtitle: "Utilitários, Migrações & Consultas",
    description:
      "Central de utilitários operacionais, importação de e-mails (Gmail, Google Workspace e IMAP), migração Conta Azul (API v2) e consultas públicas BrasilAPI (CNPJ, CEP, DDD, Feriados e Bancos/IBGE).",
    icon: IconTools,
    order: 8.8,
  },
  design: {
    id: "design",
    slug: "d",
    aliases: ["design", "design-system", "design_system", "design-md"],
    label: "Design",
    subtitle: "Sistemas de Design e Tokens",
    description:
      "Catálogo multi-sistema de Design Systems oficiais (SoftForge Design e Design Suíço), tokens, wireframes e componentes interativos.",
    icon: IconLayout,
    order: 8.7,
  },
  agentico: {
    id: "agentico",
    slug: "ia",
    aliases: ["agentico", "terminal", "agêntico", "agentes", "pty", "shell", "hermes-terminal"],
    label: "Agêntico",
    subtitle: "Projetos, Tarefas Autônomas, Agentes IA & Terminais",
    description: "Central Agêntica de Projetos de Código & Produto, Tarefas Autônomas de IA, Agentes TUI (Hermes, Gemini/Agy, Claude, Codex & OpenCode), Consoles POSIX PTY, Comandos Rápidos e Perfis de Execução.",
    icon: IconRobot,
    order: 9,
    mobileReady: true,
  },
  carroz: {
    id: "carroz",
    slug: "carroz",
    aliases: ["carroz", "revenda", "veiculos", "loja"],
    label: "Carroz",
    subtitle: "Estoque, Vitrine & Vendas",
    description: "Gestão multi-tenant de revendas de veículos, Tabela FIPE, vitrine pública, leads, propostas e vendas.",
    icon: IconCar,
    order: 8.9,
  },
  legendarios: {
    id: "legendarios",
    slug: "legendarios",
    aliases: ["legendarios", "valedasmesas", "bora-legendario", "patches"],
    label: "Legendários",
    subtitle: "Comunidade, TOPs, Patches & Servos",
    description: "Painel integrado da Plataforma Bora Legendário (Vale das Mesas) com KPIs, busca na base e validação de patches.",
    icon: IconMountain,
    order: 8.95,
  },
  conta: {
    id: "conta",
    slug: "conta",
    aliases: ["minha-conta", "account", "perfil"],
    label: "Minha Conta",
    subtitle: "Perfil, Meu Feed, Endereço, Segurança & Pagamentos",
    description: "Central pessoal de identidade, Meu Feed no workspace, endereço, segurança da conta e gestão de pagamentos.",
    icon: IconUser,
    order: 99,
    showInLauncher: false,
    mobileReady: true,
  },
};

/**
 * Catálogo declarativo de features (Slices) conhecidas do SoftForge.
 * O carregamento real do componente ocorre via `import.meta.glob` para passar no Deletion Test:
 * se uma pasta de fatia opcional for removida pelo `prune_slices.py`, o build do Vite/TypeScript
 * continua 100% íntegro.
 */
const FEATURE_CATALOG: Record<string, FeatureMetadata> = {
  // =========================================================================
  // APP: Home (`appId: "home"` — rotas `/home/<slug>`)
  // =========================================================================
  startpage: {
    id: "startpage",
    appId: "home",
    slug: "inicio",
    aliases: ["startpage", "launchpad"],
    label: "Início",
    icon: IconHome,
    exportName: "StartpageView",
    category: "core",
    order: 1,
    showInSidebar: true,
    customShellLayout: true,
  },
  ai_chat: {
    id: "ai_chat",
    appId: "home",
    slug: "chat",
    aliases: ["assistente", "ai_chat", "ai-chat", "chat-ia", "assistant", "copiloto"],
    label: "Assistente IA",
    icon: IconSparkles,
    exportName: "AiChatView",
    category: "addon",
    order: 5,
    showInSidebar: true,
    customShellLayout: true,
  },

  // =========================================================================
  // APP: Agêntico (`appId: "agentico"` — rotas `/ia/<slug>`)
  // =========================================================================
  projects: {
    id: "projects",
    appId: "agentico",
    slug: "projetos",
    aliases: ["proj", "projects"],
    label: "Projetos",
    icon: IconFolders,
    exportName: "ProjectsView",
    category: "addon",
    order: 5,
    showInSidebar: true,
    sidebarSection: "Orquestração",
  },
  dev_tasks: {
    id: "dev_tasks",
    appId: "agentico",
    slug: "tarefas",
    aliases: ["tarefas-ia", "dev_tasks", "dev-tasks", "agent-tasks"],
    label: "Tarefas de IA",
    icon: IconListCheck,
    exportName: "DevTasksView",
    category: "addon",
    order: 2,
    showInSidebar: true,
    sidebarSection: "Orquestração",
    mobileReady: true,
    mobileNav: { order: 1, label: "Tarefas" },
  },
  ai_providers: {
    id: "ai_providers",
    appId: "agentico",
    slug: "provedores",
    aliases: ["provedores-ia", "ai-providers", "catalogo-ia", "modelos"],
    label: "Provedores",
    icon: IconCpu,
    exportName: "AiProvidersView",
    category: "addon",
    order: 10,
    showInSidebar: true,
    sidebarSection: "Plataforma IA",
  },
  ai_assistants: {
    id: "ai_assistants",
    appId: "agentico",
    slug: "assistentes",
    aliases: ["assistentes-ia", "ai-assistants", "personas"],
    label: "Assistentes",
    icon: IconRobot,
    exportName: "AiAssistantsView",
    category: "addon",
    order: 12,
    showInSidebar: true,
    sidebarSection: "Plataforma IA",
  },
  ai_prompts: {
    id: "ai_prompts",
    appId: "agentico",
    slug: "prompts",
    aliases: ["biblioteca-prompts", "prompt-templates", "ai-prompts"],
    label: "Prompts",
    icon: IconTemplate,
    exportName: "AiPromptsView",
    category: "addon",
    order: 14,
    showInSidebar: true,
    sidebarSection: "Plataforma IA",
  },
  skills: {
    id: "skills",
    appId: "agentico",
    slug: "skills",
    aliases: ["hub-skills", "agent-skills", "purple-skills", "catalogo-skills"],
    label: "Skills",
    icon: IconSparkles,
    exportName: "SkillsView",
    category: "addon",
    order: 16,
    showInSidebar: true,
    sidebarSection: "Plataforma IA",
  },
  knowledge: {
    id: "knowledge",
    appId: "agentico",
    slug: "rag",
    aliases: ["conhecimento", "knowledge", "pgvector"],
    label: "Conhecimento",
    icon: IconBrain,
    exportName: "KnowledgeView",
    category: "addon",
    order: 18,
    showInSidebar: true,
    sidebarSection: "Plataforma IA",
  },
  mcp: {
    id: "mcp",
    appId: "agentico",
    slug: "mcp",
    aliases: ["mcp-server", "servidor-mcp", "model-context-protocol"],
    label: "Servidor MCP",
    icon: IconPlugConnected,
    exportName: "McpServerView",
    category: "addon",
    order: 20,
    showInSidebar: true,
    sidebarSection: "Plataforma IA",
  },
  terminal_agy: {
    id: "terminal_agy",
    appId: "agentico",
    slug: "agy",
    aliases: ["gemini", "gemini-agy", "antigravity", "agy-cli"],
    label: "Gemini",
    icon: IconSparkles,
    exportName: "TerminalView",
    category: "addon",
    order: 22,
    showInSidebar: true,
    sidebarSection: "Agentes",
    customShellLayout: true,
    mobileReady: true,
    mobileNav: { order: 2, label: "Agentes" },
  },
  terminal_claude: {
    id: "terminal_claude",
    appId: "agentico",
    slug: "claude",
    aliases: ["claude-code", "anthropic", "claude-cli"],
    label: "Claude",
    icon: IconCodeAsterisk,
    exportName: "TerminalView",
    category: "addon",
    order: 24,
    showInSidebar: true,
    sidebarSection: "Agentes",
    customShellLayout: true,
    mobileReady: true,
  },
  terminal_codex: {
    id: "terminal_codex",
    appId: "agentico",
    slug: "codex",
    aliases: ["openai-codex", "openai", "codex-cli"],
    label: "Codex",
    icon: IconBrandOpenai,
    exportName: "TerminalView",
    category: "addon",
    order: 26,
    showInSidebar: true,
    sidebarSection: "Agentes",
    customShellLayout: true,
    mobileReady: true,
  },
  terminal_opencode: {
    id: "terminal_opencode",
    appId: "agentico",
    slug: "opencode",
    aliases: ["open-code", "opencode-cli", "oc"],
    label: "OpenCode",
    icon: IconSourceCode,
    exportName: "TerminalView",
    category: "addon",
    order: 27,
    showInSidebar: true,
    sidebarSection: "Agentes",
    customShellLayout: true,
    mobileReady: true,
  },
  terminal_hermes: {
    id: "terminal_hermes",
    appId: "agentico",
    slug: "hermes",
    aliases: ["agentes", "agentes-tui", "hermes-tui"],
    label: "Hermes",
    icon: IconRobot,
    exportName: "TerminalView",
    category: "addon",
    order: 28,
    showInSidebar: true,
    sidebarSection: "Agentes Autônomos",
    customShellLayout: true,
    mobileReady: true,
  },
  terminal: {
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
    exportName: "TerminalView",
    category: "addon",
    order: 30,
    showInSidebar: true,
    sidebarSection: "Operação",
    customShellLayout: true,
    mobileReady: true,
    mobileNav: { order: 3, label: "Console" },
  },
  terminal_comandos: {
    id: "terminal_comandos",
    appId: "agentico",
    slug: "cmd",
    aliases: ["comandos", "snippets", "quick-commands", "atalhos"],
    label: "Comandos Rápidos",
    icon: IconBolt,
    exportName: "TerminalView",
    category: "addon",
    order: 40,
    showInSidebar: true,
    sidebarSection: "Operação",
    customShellLayout: true,
  },
  terminal_perfis: {
    id: "terminal_perfis",
    appId: "agentico",
    slug: "perfis",
    aliases: ["diretorios", "profiles", "cwds", "bridge"],
    label: "Perfis & Diretórios",
    icon: IconFolders,
    exportName: "TerminalView",
    category: "addon",
    order: 50,
    showInSidebar: true,
    sidebarSection: "Operação",
    customShellLayout: true,
  },

  // =========================================================================
  // APP: SoftForge Core (`appId: "core"` — rotas `/<slug>`)
  // =========================================================================
  billing: {
    id: "billing",
    appId: "conta",
    slug: "pagamentos",
    aliases: ["pix", "faturamento", "billing", "planos", "assinatura"],
    label: "Pagamentos",
    icon: IconCreditCard,
    exportName: "BillingView",
    category: "addon",
    order: 50,
    showInSidebar: true,
    sidebarSection: "Conta & Acesso",
    allowedRoles: ["owner", "admin"],
  },
  notifications: {
    id: "notifications",
    appId: "core",
    slug: "notifs",
    aliases: ["notificacoes", "notifications"],
    label: "Notificações",
    icon: IconBell,
    exportName: "NotificationsView",
    category: "core",
    order: 55,
    showInSidebar: false,
    sidebarSection: "Governança",
  },
  audit: {
    id: "audit",
    appId: "core",
    slug: "audit",
    aliases: ["auditoria"],
    label: "Auditoria",
    icon: IconShieldCheck,
    exportName: "AuditView",
    category: "core",
    order: 90,
    showInSidebar: true,
    sidebarSection: "Governança",
  },
  webhooks: {
    id: "webhooks",
    appId: "core",
    slug: "hooks",
    aliases: ["webhooks", "webhook"],
    label: "Webhooks",
    icon: IconWebhook,
    exportName: "WebhooksView",
    category: "core",
    order: 70,
    showInSidebar: true,
    sidebarSection: "Integrações",
  },
  apikeys: {
    id: "apikeys",
    appId: "core",
    slug: "chaves",
    aliases: ["chaves-api", "apikeys", "api-keys"],
    label: "Chaves de API",
    icon: IconKey,
    exportName: "ApiKeysView",
    category: "core",
    order: 80,
    showInSidebar: true,
    sidebarSection: "Integrações",
  },
  arquivos_inicio: {
    id: "arquivos_inicio",
    appId: "arquivos",
    slug: "inicio",
    aliases: ["home", "painel", "visao-geral", "recentes", "arquivos_inicio"],
    label: "Início",
    icon: IconHome,
    exportName: "StorageView",
    category: "core",
    order: 5,
    showInSidebar: true,
    sidebarSection: "Acervo",
    customShellLayout: true,
  },
  arquivos_acervo: {
    id: "arquivos_acervo",
    appId: "arquivos",
    slug: "acervo",
    aliases: ["todos", "catalogo", "cofre", "arquivos_acervo"],
    label: "Todos os Arquivos",
    icon: IconFiles,
    exportName: "StorageView",
    category: "core",
    order: 10,
    showInSidebar: true,
    sidebarSection: "Acervo",
    customShellLayout: true,
  },
  arquivos_pessoais: {
    id: "arquivos_pessoais",
    appId: "arquivos",
    slug: "meus",
    aliases: ["meus-arquivos", "pessoais", "personal", "meu-drive"],
    label: "Meus Arquivos",
    icon: IconUser,
    exportName: "StorageView",
    category: "core",
    order: 12,
    showInSidebar: false,
    sidebarSection: "Acervo",
    customShellLayout: true,
  },
  storage: {
    id: "storage",
    appId: "arquivos",
    slug: "pastas",
    aliases: [
      "rede",
      "compartilhados",
      "storage",
      "anexos",
      "explorer",
      "explorador",
      "shared",
      "pastas-compartilhadas",
    ],
    label: "Pastas",
    icon: IconFolders,
    exportName: "StorageView",
    category: "core",
    order: 30,
    showInSidebar: true,
    sidebarSection: "Acervo",
    customShellLayout: true,
  },
  arquivos_repo: {
    id: "arquivos_repo",
    appId: "arquivos",
    slug: "repo",
    aliases: ["servidor", "servidor-repo", "var-repo"],
    label: "Servidor (repo)",
    icon: IconServer,
    exportName: "StorageView",
    category: "core",
    order: 25,
    showInSidebar: false,
    sidebarSection: "Acervo",
    customShellLayout: true,
  },
  arquivos_modulos: {
    id: "arquivos_modulos",
    appId: "arquivos",
    slug: "modulos",
    aliases: ["sistemas", "por-sistema", "anexos-modulos", "modules"],
    label: "Por Sistema",
    icon: IconBoxMultiple,
    exportName: "StorageView",
    category: "core",
    order: 20,
    showInSidebar: true,
    sidebarSection: "Acervo",
    customShellLayout: true,
  },
  arquivos_nuvem: {
    id: "arquivos_nuvem",
    appId: "arquivos",
    slug: "nuvem",
    aliases: ["cloud", "drive", "retencao", "arquivos_nuvem"],
    label: "Nuvem & Retenção",
    icon: IconCloud,
    exportName: "StorageView",
    category: "core",
    order: 40,
    showInSidebar: true,
    sidebarSection: "Governança",
    customShellLayout: true,
  },
  arquivos_links: {
    id: "arquivos_links",
    appId: "arquivos",
    slug: "links",
    aliases: ["shares", "links-externos", "compartilhamentos"],
    label: "Links Externos",
    icon: IconPlugConnected,
    exportName: "StorageView",
    category: "core",
    order: 50,
    showInSidebar: true,
    sidebarSection: "Governança",
    customShellLayout: true,
  },
  arquivos_lixeira: {
    id: "arquivos_lixeira",
    appId: "arquivos",
    slug: "lixo",
    aliases: ["lixeira", "trash", "excluidos"],
    label: "Lixeira",
    icon: IconDatabase,
    exportName: "StorageView",
    category: "core",
    order: 60,
    showInSidebar: true,
    sidebarSection: "Governança",
    customShellLayout: true,
  },
  company: {
    id: "company",
    appId: "core",
    slug: "empresa",
    aliases: ["empresa", "tenant", "identidade", "personalizacao"],
    label: "Empresa",
    icon: IconBuilding,
    exportName: "CompanyView",
    category: "core",
    order: 105,
    showInSidebar: true,
    sidebarSection: "Identidade & UI",
  },
  themes: {
    id: "themes",
    appId: "core",
    slug: "temas",
    aliases: ["aparencia", "themes", "cores"],
    label: "Aparência",
    icon: IconPalette,
    exportName: "ThemesView",
    category: "core",
    order: 110,
    showInSidebar: true,
    sidebarSection: "Identidade & UI",
  },
  design_system: {
    id: "design_system",
    appId: "design",
    slug: "sf-design",
    aliases: ["design-md", "design-system", "design_system", "softforge-design", "ui"],
    label: "SF Design",
    icon: IconLayout,
    exportName: "DesignSystemView",
    category: "core",
    order: 10,
    showInSidebar: true,
    sidebarSection: "Sistemas de Design",
    omitDefaultSubNavSlug: true,
  },
  suico_design: {
    id: "suico_design",
    appId: "design",
    slug: "suico-design",
    aliases: ["swiss-design", "design-suico", "suico"],
    label: "Suíço Design",
    icon: IconTemplate,
    exportName: "DesignSystemView",
    category: "core",
    order: 20,
    showInSidebar: true,
    sidebarSection: "Sistemas de Design",
    omitDefaultSubNavSlug: true,
  },
  profile: {
    id: "profile",
    appId: "conta",
    slug: "perfil",
    aliases: ["dados", "profile", "meu-perfil", "minha-conta"],
    label: "Perfil",
    icon: IconUser,
    exportName: "ProfileView",
    category: "core",
    order: 10,
    showInSidebar: true,
    sidebarSection: "Identidade",
    mobileReady: true,
    mobileNav: { order: 1, label: "Perfil" },
  },
  profile_feed: {
    id: "profile_feed",
    appId: "conta",
    slug: "feed",
    aliases: ["meu-feed", "timeline", "atividades"],
    label: "Meu Feed",
    icon: IconNews,
    exportName: "ProfileView",
    category: "core",
    order: 20,
    showInSidebar: true,
    sidebarSection: "Identidade",
  },
  profile_address: {
    id: "profile_address",
    appId: "conta",
    slug: "endereco",
    aliases: ["address", "localizacao"],
    label: "Endereço",
    icon: IconMapPin,
    exportName: "ProfileView",
    category: "core",
    order: 30,
    showInSidebar: true,
    sidebarSection: "Conta & Acesso",
    mobileReady: true,
    mobileNav: { order: 3, label: "Endereço" },
  },
  profile_security: {
    id: "profile_security",
    appId: "conta",
    slug: "seguranca",
    aliases: ["security", "senha", "2fa"],
    label: "Segurança",
    icon: IconShieldLock,
    exportName: "ProfileView",
    category: "core",
    order: 40,
    showInSidebar: true,
    sidebarSection: "Conta & Acesso",
    mobileReady: true,
    mobileNav: { order: 2, label: "Segurança" },
  },

  // =========================================================================
  // APP: Conversa CRM (`appId: "conversa"` — rotas `/crm/<slug>`)
  // =========================================================================
  conversa_inbox: {
    id: "conversa_inbox",
    appId: "conversa",
    slug: "inbox",
    aliases: ["caixa-de-entrada", "atendimento", "mensagens"],
    label: "Caixa de Entrada",
    icon: IconInbox,
    exportName: "ConversaInboxView",
    category: "addon",
    order: 10,
    showInSidebar: true,
    sidebarSection: "Atendimento",
    customShellLayout: true,
    mobileReady: true,
    mobileNav: { order: 1, label: "Conversas" },
  },
  conversa_conversas: {
    id: "conversa_conversas",
    appId: "conversa",
    slug: "conversas",
    aliases: ["conversa-auditoria", "auditoria-conversa"],
    label: "Auditoria de Conversa",
    icon: IconMessageSearch,
    exportName: "ConversaThreadAuditView",
    category: "addon",
    order: 12,
    showInSidebar: false,
    sidebarSection: "Atendimento",
  },
  conversa_groups: {
    id: "conversa_groups",
    appId: "conversa",
    slug: "grupos",
    aliases: ["groups", "grupos-whatsapp"],
    label: "Grupos",
    icon: IconUsersGroup,
    exportName: "ConversaGroupsView",
    category: "addon",
    order: 20,
    showInSidebar: true,
    sidebarSection: "Atendimento",
    customShellLayout: true,
    mobileReady: true,
    mobileNav: { order: 2, label: "Grupos" },
  },
  conversa_favorites: {
    id: "conversa_favorites",
    appId: "conversa",
    slug: "favoritos",
    aliases: ["favorites", "pastas-favoritos"],
    label: "Favoritos",
    icon: IconStar,
    exportName: "ConversaFavoritesView",
    category: "addon",
    order: 25,
    showInSidebar: false,
    sidebarSection: "Atendimento",
    customShellLayout: true,
    mobileReady: true,
    mobileNav: { order: 3, label: "Favoritos" },
  },
  conversa_social: {
    id: "conversa_social",
    appId: "conversa",
    slug: "social",
    aliases: ["comentarios", "avaliacoes", "gbp", "instagram"],
    label: "Social & GBP",
    icon: IconMessageCircle,
    exportName: "ConversaSocialView",
    category: "addon",
    order: 30,
    showInSidebar: true,
    sidebarSection: "Atendimento",
  },
  conversa_pipeline: {
    id: "conversa_pipeline",
    appId: "conversa",
    slug: "funil",
    aliases: ["pipeline", "kanban", "leads"],
    label: "Pipeline Kanban",
    icon: IconLayoutKanban,
    exportName: "ConversaPipelineView",
    category: "addon",
    order: 40,
    showInSidebar: true,
    sidebarSection: "Comercial",
  },
  conversa_contacts: {
    id: "conversa_contacts",
    appId: "conversa",
    slug: "contatos",
    aliases: ["contacts"],
    label: "Contatos",
    icon: IconUsers,
    exportName: "ConversaContactsView",
    category: "addon",
    order: 50,
    showInSidebar: true,
    sidebarSection: "Comercial",
    mobileReady: true,
    mobileNav: { order: 4, label: "Contatos" },
  },
  conversa_bookings: {
    id: "conversa_bookings",
    appId: "conversa",
    slug: "agenda",
    aliases: ["bookings", "agendamentos", "reunioes"],
    label: "Agenda",
    icon: IconCalendarEvent,
    exportName: "ConversaBookingsView",
    category: "addon",
    order: 60,
    showInSidebar: true,
    sidebarSection: "Comercial",
  },
  conversa_agent: {
    id: "conversa_agent",
    appId: "conversa",
    slug: "agente",
    aliases: ["agent", "bot", "laboratorio", "lab"],
    label: "Agente IA & Lab",
    icon: IconRobot,
    exportName: "ConversaAgentView",
    category: "addon",
    order: 70,
    showInSidebar: false,
    sidebarSection: "Inteligência",
  },
  conversa_results: {
    id: "conversa_results",
    appId: "conversa",
    slug: "metas",
    aliases: ["resultados", "results", "analytics", "capi", "atribuicao"],
    label: "Resultados",
    icon: IconChartBar,
    exportName: "ConversaResultsView",
    category: "addon",
    order: 80,
    showInSidebar: true,
    sidebarSection: "Inteligência",
  },
  whatsapp: {
    id: "whatsapp",
    appId: "conversa",
    slug: "wpp",
    aliases: ["canais", "whatsapp", "channels", "conex", "conexoes", "meta-cloud"],
    label: "Canais",
    icon: IconPlugConnected,
    exportName: "WhatsAppView",
    category: "addon",
    order: 90,
    showInSidebar: false,
    sidebarSection: "Inteligência",
  },

  // =========================================================================
  // APP: E-mail (`appId: "email"` — rotas `/mail/<slug>`)
  // =========================================================================
  webmail: {
    id: "webmail",
    appId: "email",
    slug: "inbox",
    aliases: ["entrada", "caixa-de-entrada", "email", "webmail"],
    label: "Entrada",
    icon: IconInbox,
    exportName: "WebmailView",
    category: "addon",
    order: 10,
    showInSidebar: true,
    sidebarSection: "Caixas",
    customShellLayout: true,
    mobileReady: true,
    mobileNav: { order: 1, label: "Entrada" },
  },
  webmail_shared: {
    id: "webmail_shared",
    appId: "email",
    slug: "compartilhado",
    aliases: ["shared", "caixas-compartilhadas"],
    label: "Compartilhado",
    icon: IconUsersGroup,
    exportName: "WebmailView",
    category: "addon",
    order: 15,
    showInSidebar: true,
    sidebarSection: "Caixas",
    customShellLayout: true,
    mobileReady: true,
    mobileNav: { order: 2, label: "Compartilhado" },
  },
  webmail_starred: {
    id: "webmail_starred",
    appId: "email",
    slug: "favoritos",
    aliases: ["com-estrela", "starred"],
    label: "Favoritos",
    icon: IconStar,
    exportName: "WebmailView",
    category: "addon",
    order: 20,
    showInSidebar: true,
    sidebarSection: "Caixas",
    customShellLayout: true,
    mobileReady: true,
  },
  webmail_sent: {
    id: "webmail_sent",
    appId: "email",
    slug: "enviados",
    aliases: ["sent", "enviadas"],
    label: "Enviados",
    icon: IconSend,
    exportName: "WebmailView",
    category: "addon",
    order: 30,
    showInSidebar: true,
    sidebarSection: "Caixas",
    customShellLayout: true,
    mobileReady: true,
    mobileNav: { order: 3, label: "Enviados" },
  },
  webmail_drafts: {
    id: "webmail_drafts",
    appId: "email",
    slug: "rascunhos",
    aliases: ["drafts", "rascunho"],
    label: "Rascunhos",
    icon: IconFilePencil,
    exportName: "WebmailView",
    category: "addon",
    order: 40,
    showInSidebar: true,
    sidebarSection: "Caixas",
    customShellLayout: true,
    mobileReady: true,
    mobileNav: { order: 4, label: "Rascunhos" },
  },
  webmail_archive: {
    id: "webmail_archive",
    appId: "email",
    slug: "arquivo",
    aliases: ["archive", "arquivados"],
    label: "Arquivo",
    icon: IconArchive,
    exportName: "WebmailView",
    category: "addon",
    order: 50,
    showInSidebar: true,
    sidebarSection: "Organização",
    customShellLayout: true,
    mobileReady: true,
  },
  webmail_spam: {
    id: "webmail_spam",
    appId: "email",
    slug: "spam",
    aliases: ["lixo-eletronico", "junk"],
    label: "Spam",
    icon: IconAlertOctagon,
    exportName: "WebmailView",
    category: "addon",
    order: 60,
    showInSidebar: true,
    sidebarSection: "Organização",
    customShellLayout: true,
    mobileReady: true,
  },
  webmail_trash: {
    id: "webmail_trash",
    appId: "email",
    slug: "lixeira",
    aliases: ["trash", "excluidos"],
    label: "Lixeira",
    icon: IconTrash,
    exportName: "WebmailView",
    category: "addon",
    order: 70,
    showInSidebar: true,
    sidebarSection: "Organização",
    customShellLayout: true,
    mobileReady: true,
  },
  webmail_contacts: {
    id: "webmail_contacts",
    appId: "email",
    slug: "contatos",
    aliases: ["contacts", "agenda"],
    label: "Contatos",
    icon: IconAddressBook,
    exportName: "WebmailView",
    category: "addon",
    order: 72,
    showInSidebar: true,
    sidebarSection: "Organização",
    customShellLayout: true,
    mobileReady: true,
  },
  webmail_folder: {
    id: "webmail_folder",
    appId: "email",
    slug: "pasta",
    aliases: ["folder"],
    label: "Pasta",
    icon: IconFolder,
    exportName: "WebmailView",
    category: "addon",
    order: 75,
    showInSidebar: false,
    sidebarSection: "Pastas",
    customShellLayout: true,
    mobileReady: true,
  },
  webmail_config: {
    id: "webmail_config",
    appId: "email",
    slug: "config",
    aliases: ["contas", "dominios", "assinaturas", "ferias", "smtp", "configuracoes"],
    label: "Configurações de E-mail",
    icon: IconSettings,
    exportName: "WebmailView",
    category: "addon",
    order: 80,
    showInSidebar: false,
    sidebarSection: "Organização",
    customShellLayout: true,
    mobileReady: true,
  },

  // =========================================================================
  // APP: Finanças (`appId: "financas"` — rotas `/fin/<slug>`)
  // =========================================================================
  financas_overview: {
    id: "financas_overview",
    appId: "financas",
    slug: "inicio",
    aliases: ["visao-geral", "overview", "dashboard"],
    label: "Início",
    icon: IconHome,
    exportName: "FinancasOverviewView",
    category: "addon",
    order: 5,
    showInSidebar: true,
    sidebarSection: "Visão Geral",
  },
  financas_entries: {
    id: "financas_entries",
    appId: "financas",
    slug: "lancamentos",
    aliases: ["entries", "movimentos"],
    label: "Lançamentos",
    icon: IconListDetails,
    exportName: "FinancasEntriesView",
    category: "addon",
    order: 8,
    showInSidebar: true,
    sidebarSection: "Caixa",
  },
  financas_cash_flow: {
    id: "financas_cash_flow",
    appId: "financas",
    slug: "fluxo",
    aliases: ["fluxo-de-caixa", "cash_flow", "cash-flow"],
    label: "Fluxo de Caixa",
    icon: IconArrowsLeftRight,
    exportName: "FinancasCashFlowView",
    category: "addon",
    order: 10,
    showInSidebar: true,
    sidebarSection: "Caixa",
  },
  financas_statement: {
    id: "financas_statement",
    appId: "financas",
    slug: "extrato",
    aliases: ["statement", "extrato-movimentacoes"],
    label: "Extrato",
    icon: IconFileSpreadsheet,
    exportName: "FinancasStatementView",
    category: "addon",
    order: 20,
    showInSidebar: true,
    sidebarSection: "Caixa",
  },
  financas_payables: {
    id: "financas_payables",
    appId: "financas",
    slug: "pagar",
    aliases: ["contas-a-pagar", "payables", "despesas"],
    label: "Contas a Pagar",
    icon: IconArrowUpRight,
    exportName: "FinancasPayablesView",
    category: "addon",
    order: 30,
    showInSidebar: true,
    sidebarSection: "Contas",
  },
  financas_receivables: {
    id: "financas_receivables",
    appId: "financas",
    slug: "receber",
    aliases: ["contas-a-receber", "receivables", "receitas"],
    label: "Contas a Receber",
    icon: IconArrowDownLeft,
    exportName: "FinancasReceivablesView",
    category: "addon",
    order: 40,
    showInSidebar: true,
    sidebarSection: "Contas",
  },
  financas_accounts: {
    id: "financas_accounts",
    appId: "financas",
    slug: "contas",
    aliases: ["accounts", "carteiras", "bancos", "cadastros-de-contas"],
    label: "Cadastros de Contas",
    icon: IconBuildingBank,
    exportName: "FinancasAccountsView",
    category: "addon",
    order: 50,
    showInSidebar: false,
  },
  financas_cost_centers: {
    id: "financas_cost_centers",
    appId: "financas",
    slug: "custos",
    aliases: ["centros-de-custo", "costcenters", "cost_centers", "centro-de-custos"],
    label: "Centro de Custos",
    icon: IconChartPie,
    exportName: "FinancasCostCentersView",
    category: "addon",
    order: 60,
    showInSidebar: false,
  },
  financas_categories: {
    id: "financas_categories",
    appId: "financas",
    slug: "categ",
    aliases: ["categorias", "categories", "financial_categories", "categorias-financeiras", "naturezas"],
    label: "Categorias Financeiras",
    icon: IconFolders,
    exportName: "FinancasCategoriesView",
    category: "addon",
    order: 70,
    showInSidebar: false,
  },

  // =========================================================================
  // APP: Pessoas (`appId: "pessoas"` — rotas `/pes/<slug>`)
  // =========================================================================
  pessoas_todas: {
    id: "pessoas_todas",
    appId: "pessoas",
    slug: "todas",
    aliases: ["persons", "cadastro", "diretorio"],
    label: "Todas as Pessoas",
    icon: IconUsers,
    exportName: "PessoasTodasView",
    category: "addon",
    order: 10,
    showInSidebar: true,
    sidebarSection: "Cadastro Único",
  },
  pessoas_clientes: {
    id: "pessoas_clientes",
    appId: "pessoas",
    slug: "clientes",
    aliases: ["clients", "customers"],
    label: "Clientes",
    icon: IconUserCheck,
    exportName: "PessoasClientesView",
    category: "addon",
    order: 20,
    showInSidebar: true,
    sidebarSection: "Cadastro Único",
  },
  pessoas_fornecedores: {
    id: "pessoas_fornecedores",
    appId: "pessoas",
    slug: "fornec",
    aliases: ["fornecedores", "suppliers", "providers"],
    label: "Fornecedores",
    icon: IconBuildingStore,
    exportName: "PessoasFornecedoresView",
    category: "addon",
    order: 30,
    showInSidebar: true,
    sidebarSection: "Cadastro Único",
  },
  pessoas_colaboradores: {
    id: "pessoas_colaboradores",
    appId: "pessoas",
    slug: "colab",
    aliases: ["colaboradores", "employees", "workers", "funcionarios", "equipe-interna"],
    label: "Colaboradores",
    icon: IconIdBadge2,
    exportName: "PessoasColaboradoresView",
    category: "addon",
    order: 40,
    showInSidebar: true,
    sidebarSection: "Cadastro Único",
  },
  pessoas_contatos: {
    id: "pessoas_contatos",
    appId: "pessoas",
    slug: "contatos",
    aliases: ["pessoas-contatos"],
    label: "Contatos",
    icon: IconAddressBook,
    exportName: "PessoasContatosView",
    category: "core",
    order: 42,
    showInSidebar: true,
    sidebarSection: "Cadastro Único",
  },
  members: {
    id: "members",
    appId: "pessoas",
    slug: "usuarios",
    aliases: ["equipe", "members", "rbac", "membros", "usuarios-acesso"],
    label: "Usuários",
    icon: IconShieldCheck,
    exportName: "MembersView",
    category: "core",
    order: 45,
    showInSidebar: true,
    sidebarSection: "Acesso",
  },
  pessoas_grupos: {
    id: "pessoas_grupos",
    appId: "pessoas",
    slug: "grupos",
    aliases: ["groups", "persons_groups", "grupos-de-pessoas"],
    label: "Grupos de Pessoas",
    icon: IconUsersGroup,
    exportName: "PessoasGruposView",
    category: "addon",
    order: 50,
    showInSidebar: false,
  },
  pessoas_equipes: {
    id: "pessoas_equipes",
    appId: "pessoas",
    slug: "equipes",
    aliases: ["equipes-campo", "teams", "field-teams"],
    label: "Equipes de Campo",
    icon: IconUsersGroup,
    exportName: "PessoasEquipesView",
    category: "addon",
    order: 55,
    showInSidebar: true,
    sidebarSection: "Operação de Campo",
  },
  pessoas_tecnicos: {
    id: "pessoas_tecnicos",
    appId: "pessoas",
    slug: "tecnicos",
    aliases: ["tecnicos-campo", "field-workers", "tecnicos"],
    label: "Técnicos de Campo",
    icon: IconTools,
    exportName: "PessoasTecnicosView",
    category: "addon",
    order: 60,
    showInSidebar: true,
    sidebarSection: "Operação de Campo",
  },
  pessoas_ponto: {
    id: "pessoas_ponto",
    appId: "pessoas",
    slug: "ponto",
    aliases: ["ponto-tecnicos", "attendances", "presenca"],
    label: "Ponto & Presença",
    icon: IconClockCheck,
    exportName: "PessoasPontoView",
    category: "addon",
    order: 65,
    showInSidebar: true,
    sidebarSection: "Operação de Campo",
  },
  pessoas_faturas: {
    id: "pessoas_faturas",
    appId: "pessoas",
    slug: "faturas",
    aliases: ["faturas-tecnicos", "worker-invoices", "lancamentos-tecnicos"],
    label: "Faturas de Técnicos",
    icon: IconReceipt,
    exportName: "PessoasFaturasView",
    category: "addon",
    order: 70,
    showInSidebar: true,
    sidebarSection: "Operação de Campo",
  },
  suprimentos_saldos: {
    id: "suprimentos_saldos",
    appId: "suprimentos",
    slug: "saldos",
    aliases: ["stock_list", "saldos-de-estoque", "estoque"],
    label: "Saldos de Estoque",
    icon: IconBuildingStore,
    exportName: "SuprimentosSaldosView",
    category: "addon",
    order: 10,
    showInSidebar: true,
    sidebarSection: "Operação",
  },
  suprimentos_movimentacoes: {
    id: "suprimentos_movimentacoes",
    appId: "suprimentos",
    slug: "mov",
    aliases: ["movimentacoes", "stock_operations", "operacoes", "entradas-saidas"],
    label: "Movimentações",
    icon: IconArrowsLeftRight,
    exportName: "SuprimentosMovimentacoesView",
    category: "addon",
    order: 20,
    showInSidebar: true,
    sidebarSection: "Operação",
  },
  suprimentos_inventario: {
    id: "suprimentos_inventario",
    appId: "suprimentos",
    slug: "inv",
    aliases: ["inventario", "stock_inventory", "balanco", "inventario-depositos"],
    label: "Inventários",
    icon: IconClipboardList,
    exportName: "SuprimentosInventarioView",
    category: "addon",
    order: 30,
    showInSidebar: true,
    sidebarSection: "Operação",
  },
  suprimentos_seriais: {
    id: "suprimentos_seriais",
    appId: "suprimentos",
    slug: "seriais",
    aliases: ["stock_serials", "estoque-serializado", "numeros-de-serie"],
    label: "Estoque Serializado",
    icon: IconBarcode,
    exportName: "SuprimentosSeriaisView",
    category: "addon",
    order: 40,
    showInSidebar: true,
    sidebarSection: "Operação",
  },
  suprimentos_materiais: {
    id: "suprimentos_materiais",
    appId: "suprimentos",
    slug: "itens",
    aliases: ["materiais", "materials", "catalogo-materiais", "skus"],
    label: "Catálogo de Materiais",
    icon: IconPackages,
    exportName: "SuprimentosMateriaisView",
    category: "addon",
    order: 50,
    showInSidebar: true,
    sidebarSection: "Catálogo & Auditoria",
  },
  suprimentos_servicos: {
    id: "suprimentos_servicos",
    appId: "suprimentos",
    slug: "servicos",
    aliases: ["services", "catalogo-servicos"],
    label: "Catálogo de Serviços",
    icon: IconTools,
    exportName: "SuprimentosServicosView",
    category: "addon",
    order: 60,
    showInSidebar: true,
    sidebarSection: "Catálogo & Auditoria",
  },
  suprimentos_auditoria_rfo: {
    id: "suprimentos_auditoria_rfo",
    appId: "suprimentos",
    slug: "ram",
    aliases: ["auditoria-ram", "auditoria-rfo", "stock_check_rfo", "rfo", "auditoria-baixas"],
    label: "Auditoria de RAM",
    icon: IconFileCheck,
    exportName: "SuprimentosAuditoriaRfoView",
    category: "addon",
    order: 70,
    showInSidebar: true,
    sidebarSection: "Catálogo & Auditoria",
  },
  suprimentos_depositos: {
    id: "suprimentos_depositos",
    appId: "suprimentos",
    slug: "depositos",
    aliases: ["stock_depots", "depositos-fisicos", "almoxarifados"],
    label: "Depósitos Físicos",
    icon: IconBuildingWarehouse,
    exportName: "SuprimentosDepositosView",
    category: "addon",
    order: 80,
    showInSidebar: false,
  },
  suprimentos_departamentos: {
    id: "suprimentos_departamentos",
    appId: "suprimentos",
    slug: "setores",
    aliases: ["departamentos", "stock_departments"],
    label: "Departamentos / Setores",
    icon: IconFolders,
    exportName: "SuprimentosDepartamentosView",
    category: "addon",
    order: 90,
    showInSidebar: false,
  },
  suprimentos_tipos_movimentacao: {
    id: "suprimentos_tipos_movimentacao",
    appId: "suprimentos",
    slug: "tipos",
    aliases: ["tipos-movimentacao", "stock_operation_types", "naturezas-movimentacao"],
    label: "Tipos de Movimentação",
    icon: IconArrowsLeftRight,
    exportName: "SuprimentosTiposMovimentacaoView",
    category: "addon",
    order: 100,
    showInSidebar: false,
  },
  suprimentos_tipos_justificativa: {
    id: "suprimentos_tipos_justificativa",
    appId: "suprimentos",
    slug: "justificativas",
    aliases: [
      "tipos-justificativa",
      "cadastro-tipo-justificativa",
      "justification-types",
    ],
    label: "Tipos de Justificativa",
    icon: IconListDetails,
    exportName: "SuprimentosTiposJustificativaView",
    category: "addon",
    order: 105,
    showInSidebar: false,
  },
  suprimentos_unidades: {
    id: "suprimentos_unidades",
    appId: "suprimentos",
    slug: "unid",
    aliases: ["unidades", "units", "unidades-de-medida"],
    label: "Unidades de Medida",
    icon: IconScale,
    exportName: "SuprimentosUnidadesView",
    category: "addon",
    order: 110,
    showInSidebar: false,
  },
  suprimentos_aplicacoes: {
    id: "suprimentos_aplicacoes",
    appId: "suprimentos",
    slug: "apps",
    aliases: ["aplicacoes", "materials_app_control", "aplicacoes-no-app"],
    label: "Aplicações no App",
    icon: IconBoxMultiple,
    exportName: "SuprimentosAplicacoesView",
    category: "addon",
    order: 120,
    showInSidebar: false,
  },

  // =========================================================================
  // APP: Tickets (`appId: "tickets"` — rotas `/tkt/<slug>`)
  // =========================================================================
  tickets_chamados: {
    id: "tickets_chamados",
    appId: "tickets",
    slug: "chamados",
    aliases: ["om-tickets", "tickets-list", "ocorrencias"],
    label: "Chamados",
    icon: IconTicket,
    exportName: "TicketsChamadosView",
    category: "addon",
    order: 10,
    showInSidebar: true,
  },
  tickets_tarefas: {
    id: "tickets_tarefas",
    appId: "tickets",
    slug: "tarefas",
    aliases: ["om-tasks", "backoffice-tasks", "tarefas-operacionais"],
    label: "Tarefas",
    icon: IconListCheck,
    exportName: "TicketsTarefasView",
    category: "addon",
    order: 20,
    showInSidebar: true,
  },
  tickets_acionamentos: {
    id: "tickets_acionamentos",
    appId: "tickets",
    slug: "campo",
    aliases: ["acionamentos", "fss", "field-occurs"],
    label: "Acionamentos",
    icon: IconTruckDelivery,
    exportName: "TicketsAcionamentosView",
    category: "addon",
    order: 30,
    showInSidebar: true,
  },
  tickets_pops: {
    id: "tickets_pops",
    appId: "tickets",
    slug: "pops",
    aliases: ["pops", "occur-pop", "infraestrutura", "pop-points"],
    label: "POPs & Infraestrutura",
    icon: IconServer,
    exportName: "TicketsPopsView",
    category: "addon",
    order: 35,
    showInSidebar: true,
  },
  tickets_segmentos: {
    id: "tickets_segmentos",
    appId: "tickets",
    slug: "seg",
    aliases: ["segmentos", "segmentos-categorias", "tickets-segments"],
    label: "Segmentos",
    icon: IconListDetails,
    exportName: "TicketsSegmentosView",
    category: "addon",
    order: 80,
    showInSidebar: false,
  },
  tickets_categorias: {
    id: "tickets_categorias",
    appId: "tickets",
    slug: "cat",
    aliases: ["categorias", "tipos-de-rede", "tickets-categories"],
    label: "Categorias / Tipos de Rede",
    icon: IconCategory,
    exportName: "TicketsCategoriasView",
    category: "addon",
    order: 85,
    showInSidebar: false,
  },
  tickets_status: {
    id: "tickets_status",
    appId: "tickets",
    slug: "status",
    aliases: ["status-fsm", "tickets-status"],
    label: "Status de Chamados & Campo (FSM)",
    icon: IconShieldCheck,
    exportName: "TicketsStatusView",
    category: "addon",
    order: 90,
    showInSidebar: false,
  },
  tickets_templates: {
    id: "tickets_templates",
    appId: "tickets",
    slug: "modelos",
    aliases: ["templates-tarefas", "task-templates", "prompts-backoffice"],
    label: "Templates de Tarefas & Prompts",
    icon: IconClipboardList,
    exportName: "TicketsTemplatesView",
    category: "addon",
    order: 100,
    showInSidebar: false,
  },
  tickets_canais_sla: {
    id: "tickets_canais_sla",
    appId: "tickets",
    slug: "sla",
    aliases: ["canais-sla", "importacao-ofs", "tickets-channels"],
    label: "Canais, SLA & Importação OFS",
    icon: IconPlugConnected,
    exportName: "TicketsCanaisSlaView",
    category: "addon",
    order: 110,
    showInSidebar: false,
  },

  // =========================================================================
  // APP: Docs (`appId: "docs"` — rotas `/doc/<slug>`)
  // =========================================================================
  docs: {
    id: "docs",
    appId: "docs",
    slug: "estantes",
    aliases: ["docs", "doc-estantes", "shelves", "wiki"],
    label: "Estantes",
    icon: IconBooks,
    exportName: "DocsAdminView",
    category: "addon",
    order: 1,
    showInSidebar: true,
    sidebarSection: "Acervo",
  },
  docs_livros: {
    id: "docs_livros",
    appId: "docs",
    slug: "livros",
    aliases: ["books", "doc-livros"],
    label: "Livros",
    icon: IconBook2,
    exportName: "DocsAdminView",
    category: "addon",
    order: 2,
    showInSidebar: true,
    sidebarSection: "Acervo",
  },
  docs_busca: {
    id: "docs_busca",
    appId: "docs",
    slug: "busca",
    aliases: ["search", "doc-busca"],
    label: "Busca Global",
    icon: IconSearch,
    exportName: "DocsAdminView",
    category: "addon",
    order: 3,
    showInSidebar: true,
    sidebarSection: "Acervo",
  },
  docs_manual_dev: {
    id: "docs_manual_dev",
    appId: "docs",
    slug: "manual-dev",
    aliases: ["developers", "manual-desenvolvedor"],
    label: "Manual Dev",
    icon: IconCode,
    exportName: "DocsAdminView",
    category: "addon",
    order: 4,
    showInSidebar: true,
    sidebarSection: "Desenvolvedores",
  },
  // =========================================================================
  // APP: ToolBox (`appId: "toolbox"` — rotas `/tools/<slug>`)
  // =========================================================================
  toolbox: {
    id: "toolbox",
    appId: "toolbox",
    slug: "importar-emails",
    aliases: ["toolbox", "importar", "gmail", "emails"],
    label: "Importar E-mails",
    icon: IconMail,
    exportName: "ToolBoxView",
    category: "addon",
    order: 1,
    showInSidebar: true,
    sidebarSection: "Migrações",
  },
  toolbox_conta_azul: {
    id: "toolbox_conta_azul",
    appId: "toolbox",
    slug: "conta-azul",
    aliases: ["contaazul", "erp"],
    label: "Conta Azul",
    icon: IconBuildingBank,
    exportName: "ToolBoxView",
    category: "addon",
    order: 2,
    showInSidebar: false,
    sidebarSection: "Migrações",
  },
  toolbox_conexoes: {
    id: "toolbox_conexoes",
    appId: "toolbox",
    slug: "conexoes",
    aliases: ["connections", "oauth"],
    label: "Conexões",
    icon: IconPlugConnected,
    exportName: "ToolBoxView",
    category: "addon",
    order: 3,
    showInSidebar: true,
    sidebarSection: "Migrações",
    subNavSearchPlaceholder: "Filtrar serviço ou integração...",
    subNav: [
      {
        id: "servicos",
        label: "Serviços & Credenciais",
        items: [
          {
            id: "todas",
            title: "Visão Geral",
            summary: "Todas as conexões autenticadas de E-mail e Conta Azul",
            icon: IconPlugConnected,
          },
          {
            id: "email",
            title: "E-mail (Google & IMAP)",
            summary: "Contas Gmail, Google Workspace, IMAP e credenciais Google OAuth 2.0",
            icon: IconMail,
          },
          {
            id: "conta-azul",
            title: "Conta Azul",
            summary: "Conexão, permissões e importações do Conta Azul (API v2)",
            icon: IconBuildingBank,
          },
        ],
      },
    ],
  },
  brasilapi: {
    id: "brasilapi",
    appId: "toolbox",
    slug: "br",
    aliases: ["brasilapi", "brasil-api", "dados-publicos", "receita"],
    label: "BrasilAPI",
    icon: IconDatabase,
    exportName: "BrasilApiView",
    category: "core",
    order: 10,
    showInSidebar: true,
    sidebarSection: "Consultas",
  },
  // =========================================================================
  // APP: Carroz (`appId: "carroz"` — rotas `/carroz/<slug>`)
  // =========================================================================
  carroz: {
    id: "carroz",
    appId: "carroz",
    slug: "painel",
    aliases: ["carroz", "estoque", "veiculos", "revenda"],
    label: "Carroz",
    icon: IconCar,
    exportName: "CarrozView",
    category: "addon",
    order: 1,
    showInSidebar: true,
    sidebarSection: "Revenda",
  },
  // =========================================================================
  // APP: Legendários (`appId: "legendarios"` — rotas `/legendarios/<slug>`)
  // =========================================================================
  legendarios: {
    id: "legendarios",
    appId: "legendarios",
    slug: "painel",
    aliases: ["legendarios", "valedasmesas", "bora-legendario", "patches"],
    label: "Legendários",
    icon: IconMountain,
    exportName: "LegendariosView",
    category: "addon",
    order: 1,
    showInSidebar: true,
    sidebarSection: "Comunidade",
  },
};

// Descoberta dinâmica de todas as views presentes em apps/web/src/features/<feature>/*View.tsx (Code-Splitting via React.lazy)
const viewLoaders = import.meta.glob<Record<string, unknown>>("./*/*View.tsx");

// Metadados declarativos leves por fatia (carregados sincronamente para montar Sidebar/SubNav sem baixar as Views)
const metaModules = import.meta.glob<{ FEATURE_META?: Partial<FeatureMetadata> }>(
  "./*/meta.{ts,tsx}",
  { eager: true }
);

const metaByFeatureId: Map<string, Partial<FeatureMetadata>> = (() => {
  const map = new Map<string, Partial<FeatureMetadata>>();
  for (const [metaPath, metaMod] of Object.entries(metaModules)) {
    const parts = metaPath.split("/");
    if (parts.length >= 3 && metaMod?.FEATURE_META) {
      map.set(parts[1], metaMod.FEATURE_META);
    }
  }
  return map;
})();

const LAZY_VIEW_CACHE = new Map<string, React.ComponentType>();

function resolveViewExport(
  mod: Record<string, unknown>,
  exportName?: string
): React.ComponentType {
  if (exportName && typeof mod[exportName] === "function") {
    return mod[exportName] as React.ComponentType;
  }
  if (typeof mod.default === "function") {
    return mod.default as React.ComponentType;
  }
  const firstFn = Object.entries(mod).find(
    ([key, val]) => key.endsWith("View") && typeof val === "function"
  );
  if (firstFn) {
    return firstFn[1] as React.ComponentType;
  }
  const EmptyFallbackView: React.FC = () => null;
  return EmptyFallbackView;
}

function getOrCreateLazyView(
  modulePath: string,
  loader: () => Promise<Record<string, unknown>>,
  exportName?: string
): React.ComponentType {
  const cacheKey = `${modulePath}::${exportName || "default"}`;
  const existing = LAZY_VIEW_CACHE.get(cacheKey);
  if (existing) {
    return existing;
  }
  const LazyView = React.lazy(async () => {
    const mod = await loader();
    return { default: resolveViewExport(mod, exportName) };
  });
  LAZY_VIEW_CACHE.set(cacheKey, LazyView);
  return LazyView;
}

let cachedRegisteredFeatures: RegisteredFeature[] | null = null;

function humanizeSliceName(sliceId: string): string {
  return sliceId
    .split(/[_-]/)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function slugifySliceName(sliceId: string): string {
  return sliceId.trim().toLowerCase().replace(/_/g, "-");
}

export function getAppMetadata(appId: string | undefined): AppMetadata {
  const rawKey = (appId || "core").trim().toLowerCase();
  const key = rawKey === "terminal" ? "agentico" : rawKey;
  return (
    APP_CATALOG[key] || {
      id: key,
      slug: key,
      label: humanizeSliceName(key),
      subtitle: "Aplicativo",
      description: `Módulo ${humanizeSliceName(key)}`,
      icon: IconPuzzle,
      order: 50,
    }
  );
}

/**
 * Retorna o caminho canônico curto de uma Feature levando em conta o seu App.
 * - App `core`: `/<feature.slug>` (ex.: `/proj`, `/equipe`, `/audit`)
 * - Outros Apps (ex.: `conversa` -> `crm`): `/<app.slug>/<feature.slug>` (ex.: `/crm/wpp`, `/arq/meus`)
 */
export function getFeatureBasePath(
  feature: Pick<FeatureMetadata, "appId" | "slug">,
  subSlug?: string
): string {
  const appMeta = getAppMetadata(feature.appId);
  const base = appMeta.slug
    ? `/${appMeta.slug}/${feature.slug}`
    : `/${feature.slug}`;
  return subSlug ? `${base}/${subSlug}` : base;
}

export function getRegisteredFeatures(): RegisteredFeature[] {
  if (cachedRegisteredFeatures) {
    return cachedRegisteredFeatures.slice();
  }

  const discovered: Map<string, RegisteredFeature> = new Map();
  const sortedEntries = Object.entries(viewLoaders).sort(([a], [b]) => a.localeCompare(b));

  for (const [modulePath, loader] of sortedEntries) {
    const parts = modulePath.split("/");
    if (parts.length < 3) continue;
    const featureId = parts[1];
    if (
      featureId === "dashboard" ||
      featureId === "auth" ||
      featureId === "workspaces"
    ) {
      continue;
    }

    const catalogEntry = FEATURE_CATALOG[featureId];
    const customMeta = metaByFeatureId.get(featureId) || {};
    const exportName = customMeta.exportName || catalogEntry?.exportName;
    const Component = getOrCreateLazyView(modulePath, loader, exportName);
    const resolvedAppId =
      customMeta.appId ||
      catalogEntry?.appId ||
      (featureId.startsWith("conversa_")
        ? "conversa"
        : featureId.startsWith("financas_")
          ? "financas"
          : featureId.startsWith("pessoas_")
            ? "pessoas"
            : featureId.startsWith("suprimentos_")
              ? "suprimentos"
              : featureId.startsWith("tickets_")
                ? "tickets"
                : "core");
    const canonicalSlug =
      catalogEntry?.slug || customMeta.slug || slugifySliceName(featureId);
    const aliasSet = new Set<string>([
      featureId.toLowerCase(),
      slugifySliceName(featureId),
      ...(catalogEntry?.slug ? [catalogEntry.slug] : []),
      ...(customMeta.slug ? [customMeta.slug] : []),
      ...(catalogEntry?.aliases || []),
      ...(customMeta.aliases || []),
    ]);
    aliasSet.delete(canonicalSlug);

    discovered.set(featureId, {
      id: featureId,
      appId: resolvedAppId,
      slug: canonicalSlug,
      aliases: Array.from(aliasSet),
      label: customMeta.label || catalogEntry?.label || humanizeSliceName(featureId),
      icon: customMeta.icon || catalogEntry?.icon || IconPuzzle,
      exportName: exportName || "default",
      category: customMeta.category || catalogEntry?.category || "addon",
      order: customMeta.order ?? catalogEntry?.order ?? 45,
      showInSidebar: customMeta.showInSidebar ?? catalogEntry?.showInSidebar ?? true,
      sidebarSection: customMeta.sidebarSection ?? catalogEntry?.sidebarSection,
      customShellLayout:
        customMeta.customShellLayout ?? catalogEntry?.customShellLayout ?? false,
      allowedRoles: customMeta.allowedRoles ?? catalogEntry?.allowedRoles,
      subNav: customMeta.subNav ?? catalogEntry?.subNav,
      subNavSearchPlaceholder:
        customMeta.subNavSearchPlaceholder ?? catalogEntry?.subNavSearchPlaceholder,
      mobileReady: customMeta.mobileReady ?? catalogEntry?.mobileReady,
      mobileNav: customMeta.mobileNav ?? catalogEntry?.mobileNav,
      omitDefaultSubNavSlug:
        customMeta.omitDefaultSubNavSlug ?? catalogEntry?.omitDefaultSubNavSlug,
      Component,
    });
  }

  // Propaga as views virtuais do App `Arquivos` reutilizando o componente `StorageView`
  const storageFeature = discovered.get("storage");
  if (storageFeature) {
    const virtualStorageIds = [
      "arquivos_inicio",
      "arquivos_acervo",
      "arquivos_pessoais",
      "arquivos_repo",
      "arquivos_modulos",
      "arquivos_nuvem",
      "arquivos_links",
      "arquivos_lixeira",
    ];
    for (const vId of virtualStorageIds) {
      const entry = FEATURE_CATALOG[vId];
      if (entry && !discovered.has(vId)) {
        discovered.set(vId, {
          ...entry,
          appId: entry.appId || "arquivos",
          Component: storageFeature.Component,
        });
      }
    }
  }

  // Propaga as views virtuais do App `Agêntico` reutilizando o componente `TerminalView`
  const terminalFeature = discovered.get("terminal");
  if (terminalFeature) {
    const virtualTerminalIds = [
      "terminal_hermes",
      "terminal_agy",
      "terminal_claude",
      "terminal_codex",
      "terminal_opencode",
      "terminal_comandos",
      "terminal_perfis",
    ];
    for (const vId of virtualTerminalIds) {
      const entry = FEATURE_CATALOG[vId];
      if (entry && !discovered.has(vId)) {
        discovered.set(vId, {
          ...entry,
          appId: entry.appId || "agentico",
          Component: terminalFeature.Component,
        });
      }
    }
  }

  // Propaga as views virtuais do App `E-mail` reutilizando o componente `WebmailView`
  const webmailFeature = discovered.get("webmail");
  if (webmailFeature) {
    const virtualWebmailIds = [
      "webmail_shared",
      "webmail_starred",
      "webmail_sent",
      "webmail_drafts",
      "webmail_archive",
      "webmail_spam",
      "webmail_trash",
      "webmail_contacts",
      "webmail_folder",
      "webmail_config",
    ];
    for (const vId of virtualWebmailIds) {
      const entry = FEATURE_CATALOG[vId];
      if (entry && !discovered.has(vId)) {
        discovered.set(vId, {
          ...entry,
          appId: entry.appId || "email",
          Component: webmailFeature.Component,
        });
      }
    }
  }

  // Propaga as views virtuais do App `Minha Conta` reutilizando o componente `ProfileView`
  const profileFeature = discovered.get("profile");
  if (profileFeature) {
    const virtualProfileIds = [
      "profile_feed",
      "profile_address",
      "profile_security",
    ];
    for (const vId of virtualProfileIds) {
      const entry = FEATURE_CATALOG[vId];
      if (entry && !discovered.has(vId)) {
        discovered.set(vId, {
          ...entry,
          appId: entry.appId || "conta",
          Component: profileFeature.Component,
        });
      }
    }
  }

  // Propaga as views virtuais do App `Docs` reutilizando o componente `DocsAdminView`
  const docsFeature = discovered.get("docs");
  if (docsFeature) {
    const virtualDocsIds = ["docs_livros", "docs_manual_dev", "docs_busca"];
    for (const vId of virtualDocsIds) {
      const entry = FEATURE_CATALOG[vId];
      if (entry && !discovered.has(vId)) {
        discovered.set(vId, {
          ...entry,
          appId: entry.appId || "docs",
          Component: docsFeature.Component,
        });
      }
    }
  }

  // Propaga as views virtuais do App `ToolBox` reutilizando o componente `ToolBoxView`
  const toolboxFeature = discovered.get("toolbox");
  if (toolboxFeature) {
    const virtualToolboxIds = ["toolbox_conta_azul", "toolbox_conexoes"];
    for (const vId of virtualToolboxIds) {
      const entry = FEATURE_CATALOG[vId];
      if (entry && !discovered.has(vId)) {
        discovered.set(vId, {
          ...entry,
          appId: entry.appId || "toolbox",
          Component: toolboxFeature.Component,
        });
      }
    }
  }

  // Propaga a view virtual `Suíço Design` dentro do App `Design` reutilizando `DesignSystemView`
  const designFeature = discovered.get("design_system");
  if (designFeature) {
    const suicoEntry = FEATURE_CATALOG.suico_design;
    if (suicoEntry && !discovered.has("suico_design")) {
      discovered.set("suico_design", {
        ...suicoEntry,
        appId: suicoEntry.appId || "design",
        subNav: SWISS_DESIGN_SUB_NAV,
        subNavSearchPlaceholder: "Filtrar especificação suíça...",
        Component: designFeature.Component,
      });
    }
  }

  cachedRegisteredFeatures = Array.from(discovered.values()).sort(
    (a, b) => a.order - b.order
  );
  return cachedRegisteredFeatures.slice();
}

/**
 * Retorna a lista de Aplicativos que possuem ao menos 1 Slice instalado/habilitado.
 */
export function getRegisteredApps(features?: RegisteredFeature[]): RegisteredApp[] {
  const list = features ?? getRegisteredFeatures();
  const byApp = new Map<string, RegisteredFeature[]>();

  for (const f of list) {
    const appId = f.appId || "core";
    const group = byApp.get(appId) || [];
    group.push(f);
    byApp.set(appId, group);
  }

  const apps: RegisteredApp[] = [];
  for (const [appId, appFeatures] of byApp.entries()) {
    const sortedFeatures = [...appFeatures].sort((a, b) => a.order - b.order);
    const visibleFeatures = sortedFeatures.filter((f) => f.showInSidebar !== false);
    const firstFeature = visibleFeatures[0] || sortedFeatures[0];
    if (!firstFeature) continue;

    const firstDefaultSub = firstFeature.omitDefaultSubNavSlug
      ? undefined
      : firstFeature.subNav?.[0]?.items?.[0]?.id;
    const meta = getAppMetadata(appId);
    apps.push({
      ...meta,
      defaultPath: getFeatureBasePath(firstFeature, firstDefaultSub),
      features: sortedFeatures,
    });
  }

  return apps.sort((a, b) => a.order - b.order);
}

export function resolveAppBySlug(
  slugOrId: string | undefined,
  apps?: RegisteredApp[]
): RegisteredApp | undefined {
  if (!slugOrId) return undefined;
  const normalized = slugOrId.trim().toLowerCase();
  const list = apps ?? getRegisteredApps();
  return list.find(
    (app) =>
      app.id.toLowerCase() === normalized ||
      app.slug.toLowerCase() === normalized ||
      (app.aliases && app.aliases.some((a) => a.toLowerCase() === normalized))
  );
}

export interface ParsedAppRouteSegments {
  isAppRoute: boolean;
  isLegacyAppPrefix: boolean;
  matchedApp?: RegisteredApp;
  appSegment?: string;
  sliceSegment?: string;
  subSegment?: string;
  restSegments: string[];
}

export function parseAppRouteSegments(
  segments: string[],
  apps?: RegisteredApp[]
): ParsedAppRouteSegments {
  const first = segments[0]?.toLowerCase();
  if (!first) {
    return { isAppRoute: false, isLegacyAppPrefix: false, restSegments: [] };
  }

  if (first === "app" || first === "apps") {
    const matchedApp = resolveAppBySlug(segments[1], apps);
    return {
      isAppRoute: true,
      isLegacyAppPrefix: true,
      matchedApp,
      appSegment: segments[1],
      sliceSegment: segments[2],
      subSegment: segments[3],
      restSegments: segments.slice(3),
    };
  }

  const directApp = resolveAppBySlug(first, apps);
  if (directApp && directApp.id !== "core") {
    return {
      isAppRoute: true,
      isLegacyAppPrefix: false,
      matchedApp: directApp,
      appSegment: segments[0],
      sliceSegment: segments[1],
      subSegment: segments[2],
      restSegments: segments.slice(2),
    };
  }

  return {
    isAppRoute: false,
    isLegacyAppPrefix: false,
    matchedApp: undefined,
    appSegment: undefined,
    sliceSegment: segments[0],
    subSegment: segments[1],
    restSegments: segments.slice(1),
  };
}

export function resolveFeatureBySlug(
  slugOrId: string | undefined,
  features?: RegisteredFeature[],
  appId?: string
): RegisteredFeature | undefined {
  if (!slugOrId) return undefined;
  const normalized = slugOrId.trim().toLowerCase();
  const fullList = features ?? getRegisteredFeatures();
  const scopedList = appId ? fullList.filter((f) => f.appId === appId) : fullList;

  return (
    scopedList.find(
      (f) =>
        f.slug.toLowerCase() === normalized ||
        f.id.toLowerCase() === normalized ||
        (f.aliases && f.aliases.some((a) => a.toLowerCase() === normalized))
    ) ||
    // Fallback global caso o usuário acesse um alias sem o prefixo /app/<app>
    (appId
      ? undefined
      : fullList.find(
          (f) =>
            f.slug.toLowerCase() === normalized ||
            f.id.toLowerCase() === normalized ||
            (f.aliases && f.aliases.some((a) => a.toLowerCase() === normalized))
        ))
  );
}

/**
 * Retorna exclusivamente os aplicativos habilitados na grade principal Mobile (`mobileReady: true`),
 * mantendo `home` (raiz) e `conta` (atalho de cabeçalho) separados.
 */
export function getMobileReadyApps(apps?: RegisteredApp[]): RegisteredApp[] {
  const list = apps ?? getRegisteredApps();
  return list.filter(
    (app) => app.mobileReady === true && app.id !== "home" && app.id !== "conta"
  );
}

/**
 * Retorna os slices habilitados na barra inferior mobile para um App específico,
 * ordenados por `mobileNav.order`.
 */
export function getMobileNavFeaturesForApp(
  appId: string,
  features?: RegisteredFeature[]
): RegisteredFeature[] {
  const list = features ?? getRegisteredFeatures();
  return list
    .filter((f) => f.appId === appId && f.mobileReady === true && Boolean(f.mobileNav))
    .sort((a, b) => (a.mobileNav?.order ?? 99) - (b.mobileNav?.order ?? 99));
}

/**
 * Resolve a rota de entrada padrão de um App no Mobile, priorizando a primeira
 * fatia `mobileReady: true` (ex.: `/ia/tarefas` no Agêntico em vez de `/ia/projetos`).
 */
export function getMobileAppDefaultPath(
  app: RegisteredApp,
  features?: RegisteredFeature[]
): string {
  const list = (features ?? app.features ?? getRegisteredFeatures()).filter(
    (f) => f.appId === app.id && f.mobileReady === true
  );
  if (list.length === 0) return app.defaultPath;
  const navFirst = list
    .filter((f) => Boolean(f.mobileNav))
    .sort((a, b) => (a.mobileNav?.order ?? 99) - (b.mobileNav?.order ?? 99));
  const target = navFirst[0] || [...list].sort((a, b) => a.order - b.order)[0];
  if (!target) return app.defaultPath;
  const firstDefaultSub = target.subNav?.[0]?.items?.[0]?.id;
  return getFeatureBasePath(target, firstDefaultSub);
}

