export interface DesignSectionMeta {
  id: string;
  title: string;
  groupId: "fundamentos" | "formularios" | "componentes" | "governanca";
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
    summary:
      "Regras visuais e padrões de UI/UX para humanos e agentes.",
  },
  {
    id: "wireframe",
    title: "Wireframe & Esqueleto",
    groupId: "fundamentos",
    summary:
      "Planta baixa de margens, áreas, zonas e cotas do esqueleto.",
  },
  {
    id: "cores-tokens",
    title: "Cores, Tokens & Status",
    groupId: "fundamentos",
    summary:
      "Tokens semânticos de cores, bordas e uso de StatusBadge.",
  },
  {
    id: "tipografia-icones",
    title: "Tipografia & Ícones",
    groupId: "fundamentos",
    summary:
      "Matriz de tamanhos de fonte, escala e catálogo de ícones.",
  },
  {
    id: "formularios-inputs",
    title: "Formulários & Inputs",
    groupId: "formularios",
    summary:
      "Campos de texto, limpeza rápida (×) e máscaras de entrada.",
  },
  {
    id: "selects-switches",
    title: "Selects (Lupa) & Switches",
    groupId: "formularios",
    summary:
      "Seletores pesquisáveis com lupa, switches e caixas de opção.",
  },
  {
    id: "upload-midia",
    title: "Anexos, Upload & Paste",
    groupId: "formularios",
    summary:
      "Envio de arquivos com colagem Ctrl+V, miniaturas e recorte.",
  },
  {
    id: "botoes-acoes",
    title: "Botões & Menu Kebab",
    groupId: "componentes",
    summary:
      "Variantes de botões e menu de ações Kebab em Portal.",
  },
  {
    id: "topos-filtros",
    title: "Topos & Barra de Filtros",
    groupId: "componentes",
    summary:
      "Cabeçalhos de página canônicos e barra de filtros de lista.",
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
    summary:
      "Cabeçalhos de cards, alertas contextuais e janelas modais.",
  },
  {
    id: "inventario-telas",
    title: "Inventário de Fatias & Rotas",
    groupId: "governanca",
    summary:
      "Catálogo automático de rotas e módulos ativos no sistema.",
  },
];

export const DESIGN_SUB_NAV = DESIGN_GROUPS.map((group) => ({
  id: group.id,
  label: group.label,
  items: DESIGN_SECTIONS.filter((sec) => sec.groupId === group.id).map((sec) => ({
    id: sec.id,
    title: sec.title,
    summary: sec.summary,
  })),
}));

export const DESIGN_MD_RAW = `# SoftForge — Design System & UI/UX Specification (DESIGN.md)

> **Fonte Única de Verdade Visual para Desenvolvedores e Agentes de IA (\`Antigravity\` & \`Hermes\`)**
> **Vitrine Interativa ao Vivo:** \`/design-system\` (\`apps/web/src/features/design_system/DesignSystemView.tsx\`)
> **Painel do Operador (White-Labeling por Tenant):** \`/temas\` (\`apps/web/src/features/themes/ThemesView.tsx\`)

---

## 1. Separação Arquitetural: \`/temas\` (Operador) vs. \`/design-system\` (Engenharia & Agentes)

1. **\`/temas\` (Opções do Tema — Operador do Workspace) & \`/perfil\` (Preferência Individual da Sessão):**
   - \`/temas\` é destinado ao administrador do tenant para configurar globalmente **Cor Primária**, **Intensidade do Arredondamento (\`border-radius\` de \`0px\` a \`24px\`)**, **Escala Global de Tipografia (\`font_scale\` de \`85%\` a \`125%\`)**, **Logotipo** e **CSS Customizado**.
   - \`/perfil\` permite que cada usuário ajuste sua própria **Escala Individual de Fontes (\`preferred_font_scale\` de \`85%\` a \`125%\`)** exclusivamente para a sua conta/sessão, sobrescrevendo o valor global de \`/temas\`.
   - Propaga instantaneamente as variáveis CSS universais (\`--sf-color-primary\`, \`--sf-radius\`, \`--sf-font-scale\`, \`--primary\`, \`--radius\`) em todo o DOM.
2. **\`/design-system\` (\`DESIGN.md\` — Engenharia, Templates e UX/UI):**
   - Destinado aos desenvolvedores e agentes autônomos de IA para governar **componentes canônicos**, **contratos de formulários e inputs**, **templates de listagem/tabelas** e **regras de acessibilidade**.
   - Todo componente de \`@/components/ui/\` obedece automaticamente aos tokens definidos em \`/temas\` (ex.: se o operador escolher \`0px\` em \`/temas\`, todos os botões, inputs, cards e modais ficam 100% retos sem alterar uma linha de código).

---

## 2. Regras Inegociáveis de Tokens e Cores

- **Proibição de Cores Fixas Arbitrárias:** NUNCA utilize cores hardcoded (\`bg-blue-600\`, \`#1abb9c\`, \`#2A3F54\`) para elementos estruturais ou ações primárias. Utilize sempre os tokens semânticos do tema:
  - \`bg-primary text-primary-foreground\` (Ação primária do tenant)
  - \`bg-card text-card-foreground border-border\` (Superfícies e containers)
  - \`bg-muted text-muted-foreground\` (Fundos secundários, cabeçalhos de tabela e estados neutros)
  - \`bg-destructive text-destructive-foreground\` (Exclusão e erros críticos)
- **Regra Pétrea sobre Uso de Badges (\`<StatusBadge />\` / \`<Badge />\`) — Opt-In Estrito:**
  - **PROIBIÇÃO ABSOLUTA EM SIDEBARS, MENUS E CABEÇALHOS:** NUNCA utilize Badges ou pílulas decorativas em Sidebars (\`DashboardLayout\`), Sub-Sidebars (\`SecondarySidebar\`), Topbar, Menus/Selects (\`SearchableSelect\`, \`ActionMenu\`), \`PageHeader\` ou \`CardHeader\`.
  - **USO EXCLUSIVO SOB PEDIDO EXPLÍCITO:** O uso de \`<StatusBadge />\` deve ocorrer **somente quando explicitamente solicitado pelo usuário** (por exemplo, na coluna \`Status\` de uma tabela operacional). É proibido espalhar badges decorativos pelo site sem necessidade.

---

## 3. Formulários, Inputs e Controles de Entrada (\`@/components/ui/\`)

- **Rótulos de Campos de Formulário (\`<label>\` — Leitura Suave Sem Negrito):** Todos os \`<label>\` de formulários e modais devem utilizar **peso regular (\`font-normal\` / \`400\`), tamanho \`12px\` (\`text-xs\`) e tom suavizado (\`text-muted-foreground\`)**, sem negrito (\`font-semibold\` / \`font-bold\`) e sem caixa alta (\`uppercase\`), garantindo leitura leve e destacando visualmente o valor digitado dentro do campo (\`text-foreground\`).
- **Busca ou Texto Limpável (\`<ClearableInput />\`):** Exibe ícone opcional à esquerda e botão rápido \`×\` à direita **apenas quando há valor preenchido**, devolvendo o foco ao input ao limpar.
- **Datas (\`<MaskedInput mask="date" />\` — \`DD/MM/AAAA\`):** **É estritamente proibido usar \`<input type="date">\` nativo do navegador.** Sempre utilize máscara \`DD/MM/AAAA\` (\`maxLength={10}\`, \`font-mono\`) ou \`mask="datetime"\` (\`DD/MM/AAAA HH:mm\`).
- **Documentos, Moeda e Códigos (\`<MaskedInput mask="cpf_cnpj | phone | cep | currency | lpu" />\`):** Formatação automática em tempo real; para \`currency\` (\`R$\`) e \`lpu\` (\`0.0.00\`), aplique alinhamento à direita e tipografia \`font-mono\`.
- **Select com Busca (\`<SearchableSelect />\`):** Exibe ícone de lupa (\`🔍\`), filtro instantâneo por digitação, botão \`×\` para limpar seleção e suporte a subtítulo por opção (sem badges).
- **Alternador Booleano (\`<Switch />\`):** Switch moderno acessível (\`role="switch"\`, \`aria-checked\`) com suporte a rótulo e descrição lateral.
- **Anexos, Imagens e Paste (\`<EntityAttachments />\` / \`AttachmentModal\`):** Suporte nativo a colagem da área de transferência (\`Ctrl+V\`), *Drag & Drop*, fila múltipla, miniatura WebP e recorte (*Crop*) integrado.
- **Janelas Modais & Modal de Tela Cheia (\`<Modal />\` — \`@/components/ui/modal\`):** Renderizado via React Portal (\`createPortal(..., document.body)\`) com bloqueio de scroll de fundo, fechamento via tecla \`Esc\` e tamanhos \`sm | md | lg | xl | full\`. O modo \`size="full"\` expande por toda a área do navegador (\`100vw × 100vh\`) com botão opcional de Restaurar/Maximizar no cabeçalho, \`subHeader\` fixo e \`footer\` fixo, ideal para conferências amplas (como Lançar Contagem em \`/app/suprimentos/inventario\`) mantendo nomes extensos de materiais em uma única linha sem quebra.

---

## 4. Botões, Ações e Menu Kebab (\`<ActionMenu />\`)

- **Ação Primária (\`variant="default"\`):** Máximo de 1 botão primário principal por topo de seção/modal, sempre acompanhado de ícone semântico à esquerda.
- **Menu Kebab Canônico (\`<ActionMenu />\` e \`<ActionMenuItem />\`):** Botão quadrado \`32x32px\` (\`h-8 w-8\`), borda suave \`border-border\`, sem seta caret (\`▼\`).
- **REGRA PÉTREA 1 (Ícone + Rótulo Obrigatórios):** Todo \`<ActionMenuItem />\` **DEVE** conter obrigatoriamente um ícone temático à esquerda **E** um rótulo textual descritivo visível à direita. É proibido criar itens de menu contendo apenas ícone sem texto.
- **REGRA PÉTREA 2 (Renderização em Portal \`position: fixed\` + Auto-Flip Sem Gerar Scroll na Grid):** O dropdown do \`<ActionMenu />\` **DEVE** ser renderizado via React Portal (\`createPortal(..., document.body)\`) com posicionamento \`fixed\` calculado a partir do botão (\`getBoundingClientRect()\`) e **inversão automática para cima** quando próximo ao limite inferior da janela, flutuando por cima da moldura do \`<DataTableCard />\` sem jamais gerar scroll na última linha da grid.

---

## 5. Shell, Sub-Sidebar Contextual (\`<SecondarySidebar />\`), Topos e Tabelas

- **Sidebar Principal & Sub-Sidebar Contextual Responsivas (\`<SecondarySidebar />\` / \`FEATURE_META.subNav\`):**
  - **Limite Superior na Topbar Existente:** A Sidebar Principal (\`w-60\` expandida / \`w-14\` colapsada, \`sticky top-0 h-screen\`) vai do topo ao rodapé da janela à esquerda; a Topbar (\`h-14 sticky top-0\`) estende-se da Sidebar Principal até a borda direita da tela; e a **Sub-Sidebar (\`<SecondarySidebar />\`) fica posicionada abaixo da Topbar existente** (\`sticky top-14 h-[calc(100vh-3.5rem)]\`), fora da área de conteúdo (\`<main>\`), entre a Sidebar Principal e \`<main>\`.
  - **Recolhimento Exclusivo na Sidebar Principal, Sub-Sidebar Fixa & Limpa, e Menu de Apps na Topbar (\`<AppLauncher />\` — \`IconGridDots\`):** O botão para colapsar/expandir a Sidebar Principal fica no início da **Topbar** (à esquerda do Breadcrumb, que só exibe o nome do Workspace quando a Sidebar está colapsada). A **Sub-Sidebar (\`<SecondarySidebar />\` e Sub-Sidebar do \`/inicio\`) é sempre fixa (\`w-56\`/\`w-60\`), sem botão de recolher, sem cabeçalho de título/ícone/slug e sem rodapé de rota**, iniciando diretamente na ação/busca do topo e lista de itens. No bloco direito da Topbar fica o **Menu de Apps (\`<AppLauncher />\`)** acionado pelo ícone de ladrilho (\`IconGridDots\` ou \`Ctrl+K\` / \`⌘K\`).
  - **Regra Pétrea de Minimalismo ("1 Função = 1 Lugar"):** É estritamente proibido duplicar o mesmo botão ou ação em dois lugares da mesma tela.
  - **Tamanhos Oficiais de Fonte nos Menus Laterais:** A Sidebar Principal utiliza **\`14px\` (\`text-sm\`, ícone \`18px\`)** nos itens de navegação, e a Sub-Sidebar Contextual utiliza **\`13px\` (\`text-[13px]\`, ícone \`15px\`)** nos itens e **\`10px\` (\`text-[10px] font-bold uppercase tracking-wider\`)** nos rótulos de grupo.
  - **Acomodação Vertical Responsiva Sem Scroll & Zero Badges:** Tanto a Sidebar Principal quanto a Sub-Sidebar possuem densidade vertical adaptativa (\`[@media(max-height:860px)]:py-1\`) para caberem 100% na altura disponível sem barra de rolagem e **nunca utilizam Badges** nos itens de navegação.
- **Regra Global de Scroll no Sistema Inteiro e Quebra de Linha Natural:**
  - **Scroll Vertical Somente Quando Necessário:** Em todo o sistema (\`DashboardLayout\`, \`Projetos\`, \`Tarefas IA\`, \`Auditoria\`, \`Design.md\`, etc.), o scroll vertical da janela só deve existir quando o conteúdo real da página ultrapassar a altura da tela.
  - **Zero Scroll Artificial em Caixas Internas:** É proibido usar \`max-h-* overflow-y-auto\` em listas internas de cards, saídas de verificação ou logs, e toda caixa de texto ou código (\`<pre>\`, \`<code>\`, \`DESIGN.md\`) deve quebrar a linha normalmente com \`whitespace-pre-wrap break-words\`.
- **Topo de Página Padrão Tabler (\`<PageHeader />\` / \`<ListingHeader />\` com \`border-b pb-4\`):**
  - **Proibido encaixotar o PageHeader em Card (\`bg-card border rounded-lg\`) ou usar \`<h2>\` manuais avulsos:** Todas as \`*View.tsx\` em \`apps/web/src/features/\` devem utilizar obrigatoriamente \`<PageHeader />\` ou \`<ListingHeader />\` (exceto views de canvas imersivo \`customShellLayout: true\` como \`/inicio\`, onde o canvas de chat abre 100% limpo sem \`<PageHeader />\`).
  - **Anatomia Canônica Minimalista (Sem \`pretitle\` e Sem \`icon\` Duplicado):** Renderizado diretamente sobre o fundo da página com divisor sutil inferior (\`border-b border-border pb-4\`), contendo \`title\` em \`<h1>\` (\`text-xl sm:text-2xl font-bold tracking-tight truncate\`) **sem repetir o ícone da Sidebar**, **\`subtitle\` conciso sempre em 1 linha (\`truncate\`, máx. ~60 caracteres)** abaixo e slot de ações (\`actions\` / \`primaryActionLabel\`) à direita.
- **Barra de Filtros (\`<ListingFilters />\`):** Posicionada acima do \`<DataTableCard />\`, com abas segmentadas e contadores à esquerda, e \`<ClearableInput />\` + \`<ActionMenu />\` global + \`<ColumnSelector />\` (\`IconColumns\`, \`32x32px\`) à direita.
- **Tabela Canônica (\`<DataTableCard />\`):**
  1. Primeira coluna à esquerda fixa (\`w-12\`) exclusiva para \`<ActionMenu />\`, representada no cabeçalho por um ícone de raio pequeno (\`<IconBolt size={13} />\`) sem alterar a altura da linha de título.
  2. Zebra Striping suave automático (\`.sf-canonical-table\`) e destaque em **cor suave** (\`tr[data-row-active="true"]\`) aplicado automaticamente em toda a linha quando o menu Kebab da linha está aberto.
  3. Rodapé de paginação posicionado **do lado de fora** da moldura da tabela.
  4. Seleção de colunas visíveis e reordenação de sequência via \`<ColumnSelector />\` na extremidade direita da barra de filtros, persistida automaticamente no banco de dados por usuário (\`users.table_columns_config\`).

---

## 6. Wireframe Estrutural, Zonas e Cotas de Layout (Blueprint — \`/design-system/wireframe\`)

| Zona | Componente / Área do Esqueleto | Altura (\`H\`) | Largura (\`W\`) | Margens, Paddings e Gaps | Classes Tailwind Oficiais |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **\`ZONA 1\`** | **Sidebar Principal (\`<aside>\`)** | \`100vh\` (\`h-screen\`) | \`240px\` (\`w-60\` exp.) / \`56px\` (\`w-14\` rec.) | Fixa no topo (\`top-0\`), borda direita \`1px\` | \`sticky top-0 h-screen w-60 / w-14 border-r bg-card z-20\` |
| **\`ZONA 1.1\`** | **Brand Header do App Ativo (Ícone + Nome do Módulo, sem subtítulo)** | \`56px\` (\`h-14\`) | \`100%\` da Sidebar | Padding H: \`14px\` (\`px-3.5\`) • Gap: \`10px\` (\`gap-2.5\`) | \`h-14 border-b border-border px-3.5 flex items-center\` |
| **\`ZONA 1.2\`** | **Seletor de Workspace (Alinhado à ZONA 2.1)** | \`44px\` (\`h-11\`) | \`100%\` da Sidebar | Padding H: \`10px\` (\`px-2.5\`) • Select: \`28px\` (\`h-7\`) | \`h-11 px-2.5 flex items-center border-b border-border bg-muted/30\` |
| **\`ZONA 1.3\`** | **Navegação de Slices (\`<nav>\`)** | \`flex-1\` | \`100%\` da Sidebar | Container: \`px-2 py-1.5 space-y-0.5\` • Item: \`px-2.5 py-1.5\` (\`14px\`) | \`px-2 py-1.5 space-y-0.5 text-sm\` |
| **\`ZONA 1.4\`** | **Rodapé de Perfil & Sessão** | \`~45px\` | \`100%\` da Sidebar | Padding: \`10px × 8px\` (\`px-2.5 py-2\`) • Avatar: \`28x28px\` | \`border-t border-border bg-muted/20 px-2.5 py-2\` |
| **\`ZONA 2\`** | **Topbar Global (\`<header>\`)** | \`56px\` (\`h-14\`) | \`calc(100vw - ZONA 1)\` | Padding H: \`24px\` (\`px-6\`) • Botões: \`32x32px\` (\`h-8 w-8\`) | \`h-14 sticky top-0 z-20 border-b bg-card/95 px-6\` |
| **\`ZONA 2.1\`** | **Barra de Abas (1ª aba [🏠 Home] + Abas da Sessão no BD)** | \`44px\` (\`h-11\`) ou \`0px\` | \`calc(100vw - ZONA 1)\` | Padding H: \`24px\` (\`px-6\`) • Abas: \`h-7\` (\`28px\`) \`gap-1.5\` | \`h-11 sticky top-14 z-20 border-b bg-card/95 backdrop-blur px-6\` |
| **\`ZONA 3\`** | **Sub-Sidebar Contextual (\`<SecondarySidebar />\` )** | \`calc(100vh - 56px)\` | \`224px\` (\`w-56\`) ou \`0px\` | Topo busca: \`p-2.5\` (\`10px\`) • Nav: \`px-2 py-2 space-y-2\` | \`w-56 sticky top-14 h-[calc(100vh-3.5rem)] border-r\` |
| **\`ZONA 4\`** | **Área Útil Principal (\`<main>\`)** | \`flex-1\` (fluida) | \`calc(100vw - ZONA 1 - ZONA 3)\` | Padding externo: \`16px 24px 24px\` (\`px-6 pt-4 pb-6\`) • Container: \`max-w-6xl mx-auto space-y-6\` | \`relative flex-1 px-6 pt-4 pb-6 bg-background min-w-0\` |
| **\`ZONA 4.1\`** | **Topo de Ações & Engrenagem (\`<PageHeader />\` / \`<ListingHeader />\` )** | \`32px\` (\`h-8\`) ou \`0px\` | \`100%\` do container | Sem título/subtítulo visíveis (\`sr-only\`) • Alinhado no canto superior direito (\`justify-end gap-2\`) | \`flex flex-wrap items-center justify-end gap-2 -mb-2\` |
| **\`ZONA 4.2\`** | **Barra de Indicadores (\`<KpiGrid />\` / \`<KpiCard />\` )** | \`~68px\` | \`100%\` (\`2\` a \`5\` colunas) | Gap entre cards: \`12px\` (\`gap-3\`) • Card: \`px-4 py-3\` (\`16px × 12px\`) | \`grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3\` |
| **\`ZONA 4.3\`** | **Barra de Filtros (\`<ListingFilters />\` )** | \`~48px\` | \`100%\` do container | Padding: \`14px × 8px\` (\`px-3.5 py-2\`) • Busca: \`h-8 w-64\` (\`32px × 256px\`) | \`rounded-lg border border-border bg-card px-3.5 py-2\` |
| **\`ZONA 4.4\`** | **Tabela Canônica (\`<DataTableCard />\` ) + Paginação** | Fluida | \`100%\` do container | 1ª Coluna Ações: \`48px\` (\`w-12\`) • Células: \`py-2 px-3\` • Paginação externa: \`space-y-2.5\` | \`overflow-x-auto rounded-lg border border-border bg-card\` |
| **\`ZONA 5\`** | **Menu Drawer Auxiliar (\`<SliceSettingsDrawer />\` )** | \`100vh\` (\`inset-y-0\`) | \`512px\` (\`max-w-lg\`) | Header: \`px-5 py-4\` • Body: \`p-5 space-y-6\` • Footer: \`p-4\` | \`fixed inset-y-0 right-0 z-50 w-full max-w-lg border-l bg-card\` |

- **Regra de Backdrop de Modais e Drawers (\`fixed inset-0 m-0\`):** Todo container de overlay (\`fixed inset-0\` ou \`fixed inset-y-0\`) renderizado dentro de views com \`.space-y-*\` deve conter \`m-0\` (reforçado globalmente em \`index.css\` por \`.fixed.inset-0, .fixed.inset-y-0, [class*="space-y-"] > .fixed { margin-top: 0 !important; margin-bottom: 0 !important; }\`), impedindo que o seletor \`.space-y-* > :not([hidden]) ~ :not([hidden])\` crie faixa sem escurecimento no topo da viewport.
- **Favicon Dinâmico por Módulo Aberto (\`updateDocumentFavicon\`):** O favicon da aba do navegador (\`link[rel="icon"]\`) reflete dinamicamente o ícone \`@tabler/icons-react\` do módulo ativo (\`Pessoas\` → \`IconUsers\`, \`Finanças\` → \`IconCoins\`, \`Suprimentos\` → \`IconPackages\`, \`Conversa\` → \`IconMessages\`, \`Core\` → ícone da fatia ativa) sobre badge \`32x32\` na cor \`--primary\` do tenant.
- **Indicador de Ambiente de Desenvolvimento na Topbar (\`isDevelopmentEnvironment\`):** Quando executado em domínio de desenvolvimento (\`dev-*\`, \`dev.*\` ou \`localhost\`), toda a faixa superior de \`56px\` / \`h-14\` — tanto o **Brand Header no topo da Sidebar Principal (\`ZONA 1.1\`)** quanto a **Topbar Global (\`ZONA 2\`)** — aplica fundo e borda em **laranja suave** (\`bg-orange-100/95 border-orange-300/80\`, preservando o mesmo tom laranja claro inclusive no modo escuro com textos e ícones escuros para contraste nítido) de ponta a ponta (\`100%\` da largura), todos os controles da Topbar (incluindo colapsar sidebar e seletor de idioma) possuem fundo transparente (\`bg-transparent\`) e exibe centralizado na Topbar o texto direto **\`"Versão de Desenvolvimento"\`** com \`IconCode\`, retornando automaticamente ao visual padrão (\`bg-card/95\`) ao ser promovido para produção via \`/atualizar-produção\`.
`;

export const CODE_SNIPPETS = {
  secondarySidebarSpec: `import type { FeatureMetadata } from "@/features/registry";
import { IconLayout } from "@tabler/icons-react";

// Qualquer fatia vertical ativa a Sub-Sidebar Contextual (entre a Sidebar e o Conteúdo)
// declarando subNav no FEATURE_META exportado pela View (Regra Pétrea: Sem Badges em menus!):
export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "design_system",
  slug: "design-system",
  label: "Design.md & UI",
  icon: IconLayout,
  category: "core",
  subNavSearchPlaceholder: "Filtrar componente ou regra...",
  subNav: [
    {
      id: "fundamentos",
      label: "1. Fundamentos & Tokens",
      items: [
        { id: "design-md", title: "DESIGN.md & Regras IA" },
        { id: "cores-tokens", title: "Cores, Tokens & Status" },
      ],
    },
  ],
};`,
  clearableAndMasked: `import { ClearableInput } from "@/components/ui/clearable-input";
import { MaskedInput } from "@/components/ui/masked-input";
import { IconSearch } from "@tabler/icons-react";

// 1. Busca ou campo limpável com botão (×) automático
<ClearableInput
  placeholder="Buscar por nome, protocolo ou tag..."
  leftIcon={<IconSearch size={14} />}
  value={search}
  onChange={(e) => setSearch(e.target.value)}
  onClear={() => setSearch("")}
/>

// 2. Data Canônica DD/MM/AAAA (Proibido <input type="date">)
<MaskedInput mask="date" value={birthDate} onValueChange={(masked) => setBirthDate(masked)} />

// 3. CPF/CNPJ, Moeda R$ e Código LPU (alinhados à direita com font-mono)
<MaskedInput mask="cpf_cnpj" value={doc} onValueChange={(masked) => setDoc(masked)} />
<MaskedInput mask="currency" value={price} onValueChange={(masked) => setPrice(masked)} />
<MaskedInput mask="lpu" value={lpuCode} onValueChange={(masked) => setLpuCode(masked)} />`,

  searchableSelectAndSwitch: `import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";

<SearchableSelect
  options={[
    { value: "sp", label: "São Paulo — Matriz", subtitle: "Datacenter Principal" },
    { value: "bh", label: "Belo Horizonte — Filial", subtitle: "Operação Minas" },
  ]}
  value={city}
  onChange={setCity}
  placeholder="Pesquisar cidade ou unidade..."
/>

<Switch
  checked={autoSync}
  onCheckedChange={setAutoSync}
  label="Sincronização em Tempo Real"
  description="Dispara webhooks automaticamente após salvar alterações."
/>`,

  buttonsAndKebab: `import { Button } from "@/components/ui/button";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { IconEdit, IconEye, IconPlus, IconTrash } from "@tabler/icons-react";

// Botões Canônicos (respeitam --sf-color-primary e --sf-radius)
<Button size="sm" className="gap-1.5">
  <IconPlus size={15} /> Novo Registro
</Button>
<Button size="sm" variant="outline">Exportar CSV</Button>

// Menu Kebab 32x32px (Regra Pétrea: Ícone + Label Obrigatórios)
<ActionMenu title="Ações do registro">
  <ActionMenuItem icon={<IconEye size={14} />} label="Visualizar Detalhes" />
  <ActionMenuItem icon={<IconEdit size={14} />} label="Editar Registro" />
  <ActionMenuSeparator />
  <ActionMenuItem icon={<IconTrash size={14} />} label="Excluir Registro" variant="danger" />
</ActionMenu>`,

  listingTemplate: `import { ListingHeader, ListingFilters } from "@/components/ui/page-header";
import { DataTableCard, EmptyState } from "@/components/ui/data-table-card";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { IconEdit, IconTrash } from "@tabler/icons-react";

<ListingHeader
  title="Catálogo de Projetos"
  subtitle="Gestão de registros com filtros e tabela padronizada."
  primaryActionLabel="Novo Projeto"
  onPrimaryAction={() => {}}
/>

<ListingFilters
  tabs={[
    { id: "all", label: "Todos", count: 24 },
    { id: "active", label: "Ativos", count: 21 },
  ]}
  activeTab={tab}
  onTabChange={setTab}
  searchValue={q}
  onSearchChange={setQ}
/>

<DataTableCard
  pagination={{ page: 1, pageSize: 10, totalItems: 24, onPageChange: setPage }}
>
  <table className="w-full text-left text-xs">
    {/* 1ª Coluna fixa w-12 para Ações + Zebra Striping + Linha Ativa Amarela */}
  </table>
</DataTableCard>`,
};
