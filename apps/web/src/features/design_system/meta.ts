import { IconLayout, IconTemplate } from "@tabler/icons-react";
import type { FeatureMetadata, SubNavGroup } from "@/features/registry";

export interface DesignSectionMeta {
  id: string;
  title: string;
  groupId: "fundamentos" | "formularios" | "componentes" | "governanca";
  summary: string;
}

export interface SwissDesignSectionMeta {
  id: string;
  title: string;
  summary: string;
}

export interface DesignGroupMeta {
  id: "fundamentos" | "formularios" | "componentes" | "governanca";
  label: string;
}

export const DESIGN_GROUPS: DesignGroupMeta[] = [
  { id: "fundamentos", label: "1. Fundamentos & Tokens" },
  { id: "formularios", label: "2. Formulários & Inputs" },
  { id: "componentes", label: "3. Componentes & Templates" },
  { id: "governanca", label: "4. Governança & Inventário" },
];

export const DESIGN_SECTIONS: DesignSectionMeta[] = [
  {
    id: "design-md",
    title: "DESIGN.md & Regras IA",
    groupId: "fundamentos",
    summary: "Regras visuais e padrões de UI/UX para humanos e agentes.",
  },
  {
    id: "wireframe",
    title: "Wireframe & Esqueleto",
    groupId: "fundamentos",
    summary: "Planta baixa de margens, áreas, zonas e cotas do esqueleto.",
  },
  {
    id: "cores-tokens",
    title: "Cores, Tokens & Status",
    groupId: "fundamentos",
    summary: "Tokens semânticos de cores, bordas e uso de StatusBadge.",
  },
  {
    id: "tipografia-icones",
    title: "Tipografia & Ícones",
    groupId: "fundamentos",
    summary: "Matriz de tamanhos de fonte, escala e catálogo de ícones.",
  },
  {
    id: "formularios-inputs",
    title: "Formulários & Inputs",
    groupId: "formularios",
    summary: "Campos de texto, limpeza rápida (×) e máscaras de entrada.",
  },
  {
    id: "selects-switches",
    title: "Selects (Lupa) & Switches",
    groupId: "formularios",
    summary: "Seletores pesquisáveis com lupa, switches e caixas de opção.",
  },
  {
    id: "upload-midia",
    title: "Anexos, Upload & Paste",
    groupId: "formularios",
    summary: "Envio de arquivos com colagem Ctrl+V, miniaturas e recorte.",
  },
  {
    id: "botoes-acoes",
    title: "Botões",
    groupId: "componentes",
    summary: "Hierarquia e variantes canônicas de botões (<Button />).",
  },
  {
    id: "menus-acao",
    title: "Menus de Ação",
    groupId: "componentes",
    summary:
      "Menu Kebab (<ActionMenu />), Menu de Seta (<ChevronActionMenu />) e Menu de Colunas (<ColumnSelector />) em Portal.",
  },
  {
    id: "topos-filtros",
    title: "Topos & Barra de Filtros",
    groupId: "componentes",
    summary: "Cabeçalhos de página canônicos e barra de filtros de lista.",
  },
  {
    id: "tabelas-grids",
    title: "Tabelas & Grids Canônicas",
    groupId: "componentes",
    summary:
      "Tabelas padronizadas com seletor/reordenador de colunas (IconColumns), ações fixas, zebra e paginação.",
  },
  {
    id: "modais-feedback",
    title: "Cards, Alertas & Modais",
    groupId: "componentes",
    summary: "Cabeçalhos de cards, alertas contextuais e janelas modais.",
  },
  {
    id: "feed-chat",
    title: "Feed de Chat & Mensagens",
    groupId: "componentes",
    summary: "Feed rolável com bolhas pastel, divisor diário e composer.",
  },
  {
    id: "playground",
    title: "Playground e Registro",
    groupId: "governanca",
    summary: "Catálogo versionado com presets, blocos e edição ao vivo.",
  },
  {
    id: "raio-x",
    title: "Raio-X e Padronização",
    groupId: "governanca",
    summary: "Auditoria AST de adoção canônica, HTML legado e desvios.",
  },
  {
    id: "palco",
    title: "Palco Visual Grid 12",
    groupId: "governanca",
    summary: "Montagem visual em 12 colunas com Blueprints e código TSX.",
  },
  {
    id: "inventario-telas",
    title: "Inventário de Fatias & Rotas",
    groupId: "governanca",
    summary: "Catálogo automático de rotas e módulos ativos no sistema.",
  },
];

export const DESIGN_SUB_NAV: SubNavGroup[] = DESIGN_GROUPS.map((group) => ({
  id: group.id,
  label: group.label,
  items: DESIGN_SECTIONS.filter((sec) => sec.groupId === group.id).map((sec) => ({
    id: sec.id,
    title: sec.title,
    summary: sec.summary,
  })),
}));

export const SWISS_DESIGN_SECTIONS: SwissDesignSectionMeta[] = [
  {
    id: "swiss-md",
    title: "SWISS_DESIGN.md",
    summary: "Especificação canônica do Estilo Tipográfico Internacional para frontends de 2ª Geração.",
  },
  {
    id: "tokens-tema",
    title: "Paleta Stone e Modos",
    summary: "Escala monocromática stone no modo claro padrão com alternância opcional para modo escuro.",
  },
  {
    id: "tipografia-grid",
    title: "Tipografia e Grid 12",
    summary: "Hierarquia IBM Plex Sans, métricas tabulares IBM Plex Mono e grid estrutural de 12 colunas.",
  },
  {
    id: "site-publico",
    title: "Site Público",
    summary: "Cabeçalho editorial, filtros limpos, cards de veículo com foto em destaque e ficha FIPE.",
  },
  {
    id: "painel-loja",
    title: "Painel da Loja",
    summary: "Sidebar enxuta, indicadores monoespaçados, tabelas sem ruído e formulários retos.",
  },
];

export const SWISS_DESIGN_SUB_NAV: SubNavGroup[] = [
  {
    id: "suico-sistema",
    label: "Sistema Suíço",
    items: SWISS_DESIGN_SECTIONS.map((sec) => ({
      id: sec.id,
      title: sec.title,
      summary: sec.summary,
      icon: IconTemplate,
    })),
  },
];

export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "design_system",
  appId: "design",
  slug: "sf-design",
  aliases: ["design", "design-system", "design_system", "design-md", "softforge-design", "ui"],
  label: "SF Design",
  icon: IconLayout,
  category: "core",
  order: 10,
  showInSidebar: true,
  sidebarSection: "Sistemas de Design",
  omitDefaultSubNavSlug: true,
  subNavSearchPlaceholder: "Filtrar componente ou regra...",
  subNav: DESIGN_SUB_NAV,
};
