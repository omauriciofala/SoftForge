export {
  DESIGN_GROUPS,
  DESIGN_SECTIONS,
  DESIGN_SUB_NAV,
  type DesignGroupMeta,
  type DesignSectionMeta,
} from "./meta";


export const DESIGN_MD_RAW = `# SoftForge — Design System & UI/UX Specification (DESIGN.md)

> **Fonte Única de Verdade Visual para Desenvolvedores e Agentes de IA (\`Antigravity\` & \`Hermes\`)**
> **Vitrine Interativa ao Vivo:** \`/design-system\` (\`apps/web/src/features/design_system/DesignSystemView.tsx\`)
> **Painel do Operador (White-Labeling por Tenant):** \`/temas\` (\`apps/web/src/features/themes/ThemesView.tsx\`)

---

## 1. Separação Arquitetural: \`/temas\` (Operador) vs. \`/design-system\` (Engenharia & Agentes)

1. **\`/temas\` (Opções do Tema — Operador do Workspace) & \`/conta/perfil\` (Preferência Individual da Sessão):**
   - \`/temas\` é destinado ao administrador do tenant para configurar globalmente **Cor Primária**, **Intensidade do Arredondamento (\`border-radius\` de \`0px\` a \`24px\`)**, **Escala Global de Tipografia (\`font_scale\` de \`85%\` a \`125%\`)**, **Logotipo** e **CSS Customizado**.
   - \`/conta/perfil\` permite que cada usuário ajuste sua própria **Escala Individual de Fontes (\`preferred_font_scale\` de \`85%\` a \`125%\`)** exclusivamente para a sua conta/sessão, sobrescrevendo o valor global de \`/temas\`.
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
- **Feed de Chat & Composer Docked (\`<ChatFeed />\` + \`<ChatComposer />\` — \`/design/feed-chat\`):** Obrigatório para fluxos de chat (proibido encaixotar feed em \`<Card>\` ou usar \`<textarea>\` avulsa). Usa viewport travado (\`isFixedViewportApp\`), feed \`bg-muted/10\` com bolha do usuário pastel (\`bg-primary/10\` + \`MarkdownRenderer variant="default"\`), bolha do assistente em \`bg-card\` sem avatar repetido, \`<ChatDateDivider />\`, carimbo clicável \`DD/MM/AA - HH:MM\`, auto-scroll inteligente com botão \`"Ir para o final"\`, \`<ChatComposer />\` auto-expansível com rascunho por \`entityKey\` e acessibilidade \`--sf-chat-font-size\` (\`11px–20px\`) via \`<ChatFontAccessibilityControl />\`.

---

## 4. Botões (\`<Button />\`) e Menus de Ação (\`<ActionMenu />\`, \`<ChevronActionMenu />\` & \`<ColumnSelector />\`)

- **Ação Primária (\`variant="default"\`):** Máximo de 1 botão primário principal por topo de seção/modal, sempre acompanhado de ícone semântico à esquerda.
- **Menu Kebab Canônico (\`<ActionMenu />\` e \`<ActionMenuItem />\` — \`/design/menus-acao\`):** Botão quadrado \`28x28px\` (\`h-7 w-7\`) em tabelas e cabeçalhos (e \`32x32px\` dentro de \`<ListingFilters />\`), sempre visível.
- **Menu de Seta Canônico (\`<ChevronActionMenu />\` — \`/design/menus-acao\`):** Gatilho \`⌄\` compacto de canto (\`placement="corner"\` ou \`inline\`), com \`revealOnHover\` e \`surface="media"\` (pill de alto contraste sobre fotos/PDFs), para bolhas de chat e cartões contextuais.
- **Menu de Colunas Canônico (\`<ColumnSelector />\` — \`/design/menus-acao\`):** Gatilho base \`28x28px\` (\`h-7 w-7\`, \`IconColumns\`), assumindo automaticamente \`32x32px\` dentro de \`<ListingFilters />\` (\`.sf-listing-filters\`) e \`36x36px\` (\`h-9 w-9\`) dentro de \`<PeriodListingFilters />\` (\`.sf-period-listing-filters\`), acoplado a \`<DataTableCard />\` via \`tableKey\`, renderizado em Portal (\`useActionMenuPortal\`) com marcação/ocultação de colunas, reordenação (\`↑\`/\`↓\` e *drag-and-drop*), trava de colunas fixas e ações rápidas \`"Mostrar todas"\` e \`"Restaurar"\`.
- **REGRA PÉTREA 1 (Ícone + Rótulo Obrigatórios):** Todo \`<ActionMenuItem />\` **DEVE** conter obrigatoriamente um ícone temático à esquerda **E** um rótulo textual descritivo visível à direita. É proibido criar itens de menu contendo apenas ícone sem texto.
- **REGRA PÉTREA 2 (Renderização em Portal \`position: fixed\` + Auto-Flip Sem Gerar Scroll na Grid):** \`<ActionMenu />\`, \`<ChevronActionMenu />\` e \`<ColumnSelector />\` renderizam via React Portal (\`createPortal(..., document.body)\`) com posicionamento \`fixed\` calculado a partir do gatilho (\`getBoundingClientRect()\`) e **inversão automática para cima** quando próximo ao limite inferior da janela.

---

## 5. Shell, Sub-Sidebar Contextual (\`<SecondarySidebar />\`), Topos e Tabelas

- **Sidebar Principal & Sub-Sidebar Contextual Responsivas (\`<SecondarySidebar />\` / \`FEATURE_META.subNav\`):**
  - **Limite Superior na Topbar Existente:** A Sidebar Principal (\`w-60\` expandida / \`w-14\` colapsada, \`sticky top-0 h-screen\`) vai do topo ao rodapé da janela à esquerda; a Topbar (\`h-12 sticky top-0\`) estende-se da Sidebar Principal até a borda direita da tela; e a **Sub-Sidebar (\`<SecondarySidebar />\`) fica posicionada abaixo da Topbar existente** (\`sticky top-12 h-[calc(100vh-3rem)]\`), fora da área de conteúdo (\`<main>\`), entre a Sidebar Principal e \`<main>\`.
  - **Recolhimento Exclusivo na Sidebar Principal, Sub-Sidebar Fixa & Limpa, e Menu de Apps na Topbar (\`<AppLauncher />\` — \`IconGridDots\`):** O botão para colapsar/expandir a Sidebar Principal fica no início da **Topbar** (à esquerda do Breadcrumb, que só exibe o nome do Workspace quando a Sidebar está colapsada). **Breadcrumb Canônico na Topbar & Proibição de Botão Voltar no Conteúdo:** todos os níveis ancestrais do Breadcrumb na Topbar (\`ZONA 2.1\`, incluindo a Vitrine Pública \`Skills Hub\`) são links clicáveis (\`hover:underline\`), rótulos consecutivos idênticos (\`Slice.label === SubItem.title\`) são unificados sem repetição, sub-rotas profundas publicam sua trilha via \`useBreadcrumbTrail\` (\`@/core/router/breadcrumb\`) com apenas a folha ativa em \`font-semibold text-foreground\` (\`aria-current="page"\`), e é proibido renderizar botões \`"← Voltar"\` na área de conteúdo (\`<main>\` / \`<PageHeader />\`). A **Sub-Sidebar (\`<SecondarySidebar />\` e Sub-Sidebar do \`/inicio\`) é sempre fixa (\`w-56\`/\`w-60\`), sem botão de recolher, sem cabeçalho de título/ícone/slug e sem rodapé de rota**, iniciando diretamente na ação/busca do topo e lista de itens. No bloco direito da Topbar fica o **Menu de Apps (\`<AppLauncher />\`)** acionado pelo ícone de ladrilho (\`IconGridDots\` ou \`Ctrl+K\` / \`⌘K\`).
  - **Regra Pétrea de Minimalismo ("1 Função = 1 Lugar"):** É estritamente proibido duplicar o mesmo botão ou ação em dois lugares da mesma tela.
  - **Tamanhos Oficiais de Fonte nos Menus Laterais:** A Sidebar Principal utiliza **\`14px\` (\`text-sm\`, ícone \`18px\`)** nos itens de navegação e **\`10px\` (\`text-[10px] font-bold uppercase tracking-wider\`)** nos rótulos fixos de seção semântica (\`sidebarSection\`), e a Sub-Sidebar Contextual utiliza **\`13px\` (\`text-[13px]\`, ícone \`15px\`)** nos itens e **\`10px\` (\`text-[10px] font-bold uppercase tracking-wider\`)** nos rótulos de grupo.
  - **Acomodação Vertical Responsiva Sem Scroll & Zero Badges:** Tanto a Sidebar Principal quanto a Sub-Sidebar possuem densidade vertical adaptativa (\`[@media(max-height:860px)]:py-1\`) para caberem 100% na altura disponível sem barra de rolagem e **nunca utilizam Badges** nos itens de navegação. Na Sidebar recolhida (\`w-14\`), os ícones \`32x32\` permanecem em lista contínua sem títulos nem divisores horizontais.
- **Regra Global de Scroll no Sistema Inteiro e Quebra de Linha Natural:**
  - **Scroll Vertical Somente Quando Necessário:** Em todo o sistema (\`DashboardLayout\`, \`Projetos\`, \`Tarefas IA\`, \`Auditoria\`, \`Design.md\`, etc.), o scroll vertical da janela só deve existir quando o conteúdo real da página ultrapassar a altura da tela.
  - **Zero Scroll Artificial em Caixas Internas:** É proibido usar \`max-h-* overflow-y-auto\` em listas internas de cards, saídas de verificação ou logs, e toda caixa de texto ou código (\`<pre>\`, \`<code>\`, \`DESIGN.md\`) deve quebrar a linha normalmente com \`whitespace-pre-wrap break-words\`.
- **Topo de Página Padrão Tabler (\`<PageHeader />\` / \`<ListingHeader />\` com \`border-b pb-4\`):**
  - **Proibido encaixotar o PageHeader em Card (\`bg-card border rounded-lg\`) ou usar \`<h2>\` manuais avulsos:** Todas as \`*View.tsx\` em \`apps/web/src/features/\` devem utilizar obrigatoriamente \`<PageHeader />\` ou \`<ListingHeader />\` (exceto views de canvas imersivo \`customShellLayout: true\` como \`/inicio\`, onde o canvas de chat abre 100% limpo sem \`<PageHeader />\`).
  - **Anatomia Canônica Minimalista (Sem \`pretitle\` e Sem \`icon\` Duplicado):** Renderizado diretamente sobre o fundo da página com divisor sutil inferior (\`border-b border-border pb-4\`), contendo \`title\` em \`<h1>\` (\`text-xl sm:text-2xl font-bold tracking-tight truncate\`) **sem repetir o ícone da Sidebar**, **\`subtitle\` conciso sempre em 1 linha (\`truncate\`, máx. ~60 caracteres)** abaixo e slot de ações (\`actions\` / \`primaryActionLabel\`) à direita.
  - **Botão Hambúrguer Canônico do Drawer na Barra de Abas (\`ZONA 2.2\` — \`IconMenu2\`) e \`<SliceSettingsDrawer />\`:** É **proibido** renderizar botão de engrenagem ou montar \`<SliceSettingsDrawer />\` dentro das páginas (\`PageHeader\`, \`ListingHeader\` ou views imersivas). O gatilho do Drawer lateral direito (\`ZONA 5\`) é o botão hambúrguer (\`IconMenu2\`, \`w-10 h-full border-l\`) fixo na extremidade direita da Barra de Abas (\`ZONA 2.2\`, sempre visível, fora do scroll horizontal) no desktop e no header do \`MobileShell\` no mobile, centralizado por \`ShellDrawerProvider\`/\`ShellDrawerHost\`.
  - **Modo Tela Cheia & Menu Kebab de Página (\`<PageFullscreenMenu />\` — Opt-In Interno à Página):** Desabilitado por padrão (\`enableFullscreen = false\`; retorna \`null\` sem opt-in). Deve ser posicionado **dentro do \`<CardHeader />\` / bloco da própria página** (nunca fora em \`ZONA 4.1\`), exibindo Menu Kebab \`28x28\` com **\`Tela Cheia\`** / **\`Restaurar\`** (\`IconArrowsMaximize\` / \`IconArrowsMinimize\`), **\`Copiar link\`**, **\`Abrir em nova aba\`** e slot opcional \`menuItems\`. Como a \`ZONA 4\` já opera em \`w-full max-w-none\`, quando o Modo Tela Cheia é ativado o shell oculta \`ZONA 1\`, \`ZONA 2\` (\`ZONA 2.1\` e \`ZONA 2.2\`) e \`ZONA 3\`, expandindo \`<main>\` *in-place* para \`100vw × 100vh\` (\`fixed inset-0 m-0 z-[45]\`, mantendo \`px-6\` e \`w-full max-w-none\`) sem desmontar a árvore React, exibindo botão rápido \`Restaurar\` ao lado do Kebab e saída via tecla \`Esc\`. (Por ora habilitado apenas em \`/design/wireframe\`.)
- **Barra de Filtros (\`<ListingFilters />\` & \`<PeriodListingFilters />\`):** Posicionada acima do \`<DataTableCard />\` ou grade de cards, com altura uniforme de **\`32px\` (\`h-8\`)** para todos os controles em \`<ListingFilters />\` (abas segmentadas, \`<ClearableInput />\`, \`<SearchableSelect />\`, \`<select>\`, \`<ViewModeToggle />\`, \`kebabMenu\` e \`<ColumnSelector />\`) e **\`36px\` (\`h-9\`)** em \`<PeriodListingFilters />\` (Período, Pesquisa, \`SearchableSelect\`, \`Mais filtros\` e \`<ColumnSelector className="h-9 w-9" />\`). Em modo \`"grid"\` de \`<ViewModeToggle />\`, \`<ColumnSelector />\` é ocultado automaticamente.
- **Tabela Canônica (\`<DataTableCard />\`):**
  1. Primeira coluna à esquerda fixa (\`w-12\`) exclusiva para \`<ActionMenu />\`, representada no cabeçalho por um ícone de raio pequeno (\`<IconBolt size={13} />\`) sem alterar a altura da linha de título.
  2. Zebra Striping suave automático (\`.sf-canonical-table\`) e destaque em **cor suave** (\`tr[data-row-active="true"]\`) aplicado automaticamente em toda a linha quando o menu Kebab da linha está aberto.
  3. Rodapé de paginação posicionado **do lado de fora** da moldura da tabela.
  4. Seleção de colunas visíveis e reordenação de sequência via \`<ColumnSelector />\` na extremidade direita da barra de filtros, persistida automaticamente no banco de dados por usuário (\`users.table_columns_config\`).
  5. Ordenação automática de colunas de data (\`▲\`/\`▼\` via \`IconCaretUpFilled\`/\`IconCaretDownFilled\`, \`aria-sort\`, ciclo efêmero \`Padrão → Decrescente → Crescente → Padrão\`), com overrides (\`data-col-type="date"\`, \`data-sortable\`, \`data-sort-value\`), datas vazias sempre no final, data principal em células compostas e modo controlado \`sort\`/\`onSortChange\` para grids paginadas.

---

## 6. Wireframe Estrutural, Zonas e Cotas de Layout (Blueprint — \`/design-system/wireframe\`)

| Zona | Componente / Área do Esqueleto | Altura (\`H\`) | Largura (\`W\`) | Margens, Paddings e Gaps | Classes Tailwind Oficiais |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **\`ZONA 1\`** | **Sidebar Principal (\`<aside>\`)** | \`100vh\` (\`h-screen\`) | \`240px\` (\`w-60\` exp.) / \`56px\` (\`w-14\` rec.) | Fixa no topo (\`top-0\`), borda direita \`1px\` | \`sticky top-0 h-screen w-60 / w-14 border-r bg-card z-20\` |
| **\`ZONA 1.1\`** | **Brand Header do App Ativo (Ícone + Nome do Módulo, sem subtítulo)** | \`48px\` (\`h-12\`) | \`100%\` da Sidebar | Padding H: \`14px\` (\`px-3.5\`) • Gap: \`10px\` (\`gap-2.5\`) | \`h-12 border-b border-border px-3.5 flex items-center\` |
| **\`ZONA 1.2\`** | **Seletor de Workspace (Alinhado à ZONA 2.2)** | \`38px\` (\`h-[38px]\`) | \`100%\` da Sidebar | Padding H: \`10px\` (\`px-2.5\`) • Select: \`28px\` (\`h-7\`) | \`h-[38px] px-2.5 flex items-center border-b border-border bg-muted/30\` |
| **\`ZONA 1.3\`** | **Navegação de Slices (\`<nav>\`)** | \`flex-1\` | \`100%\` da Sidebar | Container: \`px-2 py-2 space-y-3.5\` • Seção: \`10px uppercase\` • Item: \`px-2.5 py-1.5\` (\`14px\`) | \`px-2 py-2 space-y-3.5 text-sm\` (recolhida: lista contínua \`px-2 py-1.5 space-y-0.5\`) |
| **\`ZONA 1.4\`** | **Rodapé de Perfil & Sessão** | \`~45px\` | \`100%\` da Sidebar | Padding: \`10px × 8px\` (\`px-2.5 py-2\`) • Avatar: \`28x28px\` | \`border-t border-border bg-muted/20 px-2.5 py-2\` |
| **\`ZONA 2\`** | **Barra Superior (Topbar Global + Barra de Abas)** | \`86px\` (fixa: \`48px\` + \`38px\`) | \`calc(100vw - ZONA 1)\` | Container superior fixo (\`--sf-shell-top-offset: 86px\`) | \`sticky top-0 z-40 w-full\` |
| **\`ZONA 2.1\`** | **Topbar Global (\`<header>\`)** | \`48px\` (\`h-12\`) | \`calc(100vw - ZONA 1)\` | Padding H: \`24px\` (\`px-6\`) • Botões: \`32x32px\` (\`h-8 w-8\`) | \`h-12 sticky top-0 z-40 border-b bg-card/95 px-6\` |
| **\`ZONA 2.2\`** | **Barra de Abas (1ª aba [🏠 Home] + Abas da Sessão + Menu Hambúrguer Canônico \`IconMenu2\`)** | \`38px\` (\`h-[38px]\`) fixa | \`calc(100vw - ZONA 1)\` | Abas \`flex-1\` (\`px-2\`, \`h-full\`, \`×\` hover) • Botão hambúrguer fixo à direita (\`w-10 h-full border-l\`) fora do scroll horizontal | \`h-[38px] sticky top-12 z-20 border-b bg-background flex items-stretch\` (ativa: \`bg-card\` + linha \`2px bg-primary\`) |
| **\`ZONA 3\`** | **Sub-Sidebar Contextual (\`<SecondarySidebar />\` )** | \`calc(100vh - 86px)\` | \`224px\` (\`w-56\`) ou \`0px\` | Topo busca: \`p-2.5\` (\`10px\`) • Nav: \`px-2 py-2.5 space-y-5\` (itens sem ícone: \`pl-4\`, sem bolinhas) | \`w-56 sticky top-[86px] h-[calc(100vh-86px)] border-r\` |
| **\`ZONA 4\`** | **Área Útil Principal (\`<main>\`)** | \`flex-1\` (fluida) ou \`100vh\` (Tela Cheia) | \`calc(100vw - ZONA 1 - ZONA 3)\` ou \`100vw\` | Padding externo: \`16px 24px 24px\` (\`px-6 pt-4 pb-6\`) • Container: \`w-full max-w-none\` (100% horizontal • sem teto em ultrawide) | \`relative flex-1\` (normal) / \`fixed inset-0 m-0 z-[45] h-screen w-screen overflow-y-auto\` (Tela Cheia) |
| **\`ZONA 4.1\`** | **Topo de Ações (\`<PageHeader />\` / \`<ListingHeader />\` )** | \`32px\` (\`h-8\`) ou \`0px\` (sem ações) | \`100%\` do container | Sem título/subtítulo visíveis (\`sr-only\`) • Sem engrenagem • Exibe apenas \`actions\` à direita (\`justify-end gap-2\`) | \`!mt-0 flex flex-wrap items-center justify-end gap-2 -mb-2\` |
| **\`ZONA 4.2\`** | **Barra de Indicadores (\`<KpiGrid />\` / \`<KpiCard />\` )** | \`~68px\` | \`100%\` (\`2\` a \`5\` colunas) | Gap entre cards: \`12px\` (\`gap-3\`) • Card: \`px-4 py-3\` (\`16px × 12px\`) | \`grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3\` |
| **\`ZONA 4.3\`** | **Barra de Filtros (\`<ListingFilters />\` )** | \`~48px\` | \`100%\` do container | Padding: \`14px × 8px\` (\`px-3.5 py-2\`) • Busca: \`h-8 w-64\` (\`32px × 256px\`) | \`rounded-lg border border-border bg-card px-3.5 py-2\` |
| **\`ZONA 4.4\`** | **Tabela Canônica (\`<DataTableCard />\` ) + Paginação** | Fluida | \`100%\` do container | 1ª Coluna Ações: \`48px\` (\`w-12\`) • Células: \`py-2 px-3\` • Paginação externa: \`space-y-2.5\` | \`overflow-x-auto rounded-lg border border-border bg-card\` |
| **\`ZONA 5\`** | **Menu Drawer Auxiliar (\`<SliceSettingsDrawer />\` )** | \`100vh\` (\`inset-y-0\`) | \`512px\` (\`max-w-lg\`) | Header: \`px-5 py-4\` • Body: \`p-5 space-y-6\` • Footer: \`p-4\` | \`fixed inset-y-0 right-0 z-50 w-full max-w-lg border-l bg-card\` |

- **Regra de Backdrop de Modais e Drawers (\`fixed inset-0 m-0\`):** Todo container de overlay (\`fixed inset-0\` ou \`fixed inset-y-0\`) renderizado dentro de views com \`.space-y-*\` deve conter \`m-0\` (reforçado globalmente em \`index.css\` por \`.fixed.inset-0, .fixed.inset-y-0, [class*="space-y-"] > .fixed { margin-top: 0 !important; margin-bottom: 0 !important; }\`), impedindo que o seletor \`.space-y-* > :not([hidden]) ~ :not([hidden])\` crie faixa sem escurecimento no topo da viewport.
- **Favicon Dinâmico por Módulo Aberto (\`updateDocumentFavicon\`):** O favicon da aba do navegador (\`link[rel="icon"]\`) reflete dinamicamente o ícone \`@tabler/icons-react\` do módulo ativo (\`Pessoas\` → \`IconUsers\`, \`Finanças\` → \`IconCoins\`, \`Suprimentos\` → \`IconPackages\`, \`Conversa\` → \`IconMessages\`, \`Core\` → ícone da fatia ativa) sobre badge \`32x32\` na cor \`--primary\` do tenant.
- **Indicador de Ambiente de Desenvolvimento na Topbar (\`isDevelopmentEnvironment\`):** Quando executado em domínio de desenvolvimento (\`dev-*\`, \`dev.*\` ou \`localhost\`), toda a faixa superior de \`48px\` / \`h-12\` — tanto o **Brand Header no topo da Sidebar Principal (\`ZONA 1.1\`)** quanto a **Topbar Global (\`ZONA 2.1\`)** — aplica fundo e borda em **laranja suave** (\`bg-orange-100/95 border-orange-300/80\`, preservando o mesmo tom laranja claro inclusive no modo escuro com textos e ícones escuros para contraste nítido) de ponta a ponta (\`100%\` da largura), todos os controles da Topbar (incluindo colapsar sidebar e seletor de idioma) possuem fundo transparente (\`bg-transparent\`) e exibe centralizado na Topbar o texto direto **\`"Versão de Desenvolvimento"\`** com \`IconCode\`, retornando automaticamente ao visual padrão (\`bg-card/95\`) ao ser promovido para produção via \`/atualizar-produção\`.
`;

export const CODE_SNIPPETS = {
  secondarySidebarSpec: `import type { FeatureMetadata } from "@/features/registry";
import { IconLayout } from "@tabler/icons-react";

// Sub-Sidebar Contextual declarada via subNav no FEATURE_META:
export const FEATURE_META: Partial<FeatureMetadata> = {
  id: "design_system",
  slug: "design-system",
  label: "Design.md & UI",
  icon: IconLayout,
  category: "core",
  subNavSearchPlaceholder: "Filtrar componente...",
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

// Busca limpável
<ClearableInput
  placeholder="Buscar..."
  leftIcon={<IconSearch size={14} />}
  value={search}
  onChange={(e) => setSearch(e.target.value)}
  onClear={() => setSearch("")}
/>

// Data DD/MM/AAAA
<MaskedInput mask="date" value={birthDate} onValueChange={(masked) => setBirthDate(masked)} />

// CPF/CNPJ, Moeda e LPU
<MaskedInput mask="cpf_cnpj" value={doc} onValueChange={(masked) => setDoc(masked)} />
<MaskedInput mask="currency" value={price} onValueChange={(masked) => setPrice(masked)} />
<MaskedInput mask="lpu" value={lpuCode} onValueChange={(masked) => setLpuCode(masked)} />`,

  searchableSelectAndSwitch: `import { SearchableSelect } from "@/components/ui/searchable-select";
import { Switch } from "@/components/ui/switch";

<SearchableSelect
  options={[
    { value: "sp", label: "São Paulo", subtitle: "Matriz" },
    { value: "bh", label: "Belo Horizonte", subtitle: "Filial" },
  ]}
  value={city}
  onChange={setCity}
  placeholder="Pesquisar cidade..."
/>

<Switch
  checked={autoSync}
  onCheckedChange={setAutoSync}
  label="Sincronização automática"
/>`,

  buttonsOnly: `import { Button } from "@/components/ui/button";
import { IconDownload, IconEye, IconPlus, IconRefresh, IconTrash } from "@tabler/icons-react";

<Button size="sm" className="gap-1.5">
  <IconPlus size={15} /> Novo
</Button>
<Button size="sm" variant="outline" className="gap-1.5">
  <IconDownload size={15} /> Baixar
</Button>
<Button size="sm" variant="secondary" className="gap-1.5">
  <IconRefresh size={15} /> Atualizar
</Button>
<Button size="sm" variant="ghost" className="gap-1.5">
  <IconEye size={15} /> Visualizar
</Button>
<Button size="sm" variant="destructive" className="gap-1.5">
  <IconTrash size={15} /> Excluir
</Button>`,

  actionMenus: `import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { ChevronActionMenu } from "@/components/ui/chevron-action-menu";
import { ColumnSelector } from "@/components/ui/column-selector";
import {
  IconArrowBackUp,
  IconArrowForwardUp,
  IconDownload,
  IconEdit,
  IconEye,
  IconFolders,
  IconTrash,
} from "@tabler/icons-react";

// Menu Kebab (tabelas, filtros e cabeçalhos)
<ActionMenu title="Ações">
  <ActionMenuItem icon={<IconEye size={14} />} label="Visualizar" />
  <ActionMenuItem icon={<IconEdit size={14} />} label="Editar" />
  <ActionMenuSeparator />
  <ActionMenuItem icon={<IconTrash size={14} />} label="Excluir" variant="danger" />
</ActionMenu>

// Menu de Seta (bolhas de chat, cartões e miniaturas de mídia/PDF)
<div className="group relative rounded-lg border bg-card p-3 pr-9">
  <ChevronActionMenu surface="media" title="Opções">
    <ActionMenuItem icon={<IconArrowBackUp size={14} />} label="Responder" />
    <ActionMenuItem icon={<IconArrowForwardUp size={14} />} label="Encaminhar" />
    <ActionMenuItem icon={<IconDownload size={14} />} label="Baixar" />
    <ActionMenuItem icon={<IconFolders size={14} />} label="Arquivos" />
  </ChevronActionMenu>
</div>

// Menu de Colunas (tabelas acopladas via tableKey)
<ColumnSelector tableKey="minha-tabela" />`,

  buttonsAndKebab: `import { Button } from "@/components/ui/button";
import { ActionMenu, ActionMenuItem, ActionMenuSeparator } from "@/components/ui/action-menu";
import { IconEdit, IconEye, IconPlus, IconTrash } from "@tabler/icons-react";

<Button size="sm" className="gap-1.5">
  <IconPlus size={15} /> Novo
</Button>
<Button size="sm" variant="outline">Exportar</Button>

<ActionMenu title="Ações">
  <ActionMenuItem icon={<IconEye size={14} />} label="Visualizar" />
  <ActionMenuItem icon={<IconEdit size={14} />} label="Editar" />
  <ActionMenuSeparator />
  <ActionMenuItem icon={<IconTrash size={14} />} label="Excluir" variant="danger" />
</ActionMenu>`,

  pageHeaderAndKpis: `import { Button } from "@/components/ui/button";
import { KpiCard, KpiGrid } from "@/components/ui/kpi-card";
import { ListingHeader, PageHeader } from "@/components/ui/page-header";
import { IconCheck, IconDownload, IconFolders } from "@tabler/icons-react";

// Tela de listagem (ZONA 4.1 h-8 + ZONA 4.2 KpiGrid)
<ListingHeader
  title="Ordens de Serviço"
  subtitle="Controle operacional em campo"
  actions={
    <Button size="sm" variant="outline" className="h-8 gap-1.5 text-xs">
      <IconDownload size={14} /> Exportar
    </Button>
  }
  primaryActionLabel="Nova"
  onPrimaryAction={() => {}}
/>

<KpiGrid cols={4}>
  <KpiCard label="Total" value={42} icon={<IconFolders size={18} />} />
  <KpiCard label="Ativas" value={34} variant="success" icon={<IconCheck size={18} />} />
</KpiGrid>

// Página interna sem ações (ZONA 4.1 = 0px, título no Breadcrumb)
<PageHeader title="OS #0104" subtitle="Implantação de enlace óptico" />`,

  listingTemplate: `import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { DataTableCard } from "@/components/ui/data-table-card";
import { ListingFilters } from "@/components/ui/page-header";
import { SearchableSelect } from "@/components/ui/searchable-select";
import { usePersistedViewMode } from "@/components/ui/view-mode-toggle";
import { IconDownload, IconRefresh } from "@tabler/icons-react";

const [viewMode, setViewMode] = usePersistedViewMode("app_view_mode", "list");

<ListingFilters
  tabs={[
    { id: "all", label: "Todas", count: 24 },
    { id: "active", label: "Ativas", count: 21 },
  ]}
  activeTab={tab}
  onTabChange={setTab}
  searchValue={q}
  onSearchChange={setQ}
  rightSlot={
    <SearchableSelect
      options={cities}
      value={city}
      onChange={setCity}
      placeholder="Cidade..."
      triggerClassName="h-8"
      className="w-44"
    />
  }
  viewMode={viewMode}
  onViewModeChange={setViewMode}
  tableKey="projetos-list"
  kebabMenu={
    <ActionMenu align="right" title="Ações">
      <ActionMenuItem icon={<IconDownload size={14} />} label="Exportar" />
      <ActionMenuItem icon={<IconRefresh size={14} />} label="Atualizar" />
    </ActionMenu>
  }
/>

<DataTableCard
  tableKey="projetos-list"
  pagination={{ page: 1, pageSize: 10, totalItems: 24, onPageChange: setPage }}
>
  <table className="w-full text-left text-xs">
    {/* 1ª Coluna fixa w-12 para Ações */}
  </table>
</DataTableCard>`,
  periodListingTemplate: `import { PeriodListingFilters } from "@/components/ui/period-listing-filters";
import { SearchableSelect } from "@/components/ui/searchable-select";

<PeriodListingFilters
  period={period}
  onPeriodChange={setPeriod}
  searchValue={search}
  onSearchChange={setSearch}
  onSearchSubmit={() => setAppliedSearch(search)}
  primaryFilterSlot={
    <div className="flex flex-col gap-1 min-w-[190px]">
      <label className="text-xs font-normal text-muted-foreground">Cidade</label>
      <SearchableSelect
        options={cities}
        value={city}
        onChange={setCity}
        placeholder="Todas as cidades"
      />
    </div>
  }
  moreFiltersContent={/* Filtros avançados no popover */}
  hasMoreFiltersActive={hasMoreFilters}
  onClearAllFilters={handleClearAll}
  chips={activeChips}
  tableKey="lancamentos-periodo"
  totals={[
    { key: "open", label: "Em aberto", value: 12, onClick: () => toggle("open") },
    { key: "done", label: "Realizados", value: 34, valueClassName: "text-emerald-600" },
    { key: "total", label: "Total no período", value: 46, highlight: true },
  ]}
/>`,
  pageFullscreenMenu: `import { ActionMenuItem } from "@/components/ui/action-menu";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { PageFullscreenMenu } from "@/components/ui/page-fullscreen-menu";
import { IconDownload } from "@tabler/icons-react";

<Card>
  <CardHeader>
    <div className="flex items-center justify-between gap-3">
      <CardTitle>Wireframe & Cotas do Esqueleto</CardTitle>
      <PageFullscreenMenu
        enableFullscreen
        menuItems={
          <ActionMenuItem
            icon={<IconDownload size={14} />}
            label="Exportar"
            onClick={() => {}}
          />
        }
      />
    </div>
  </CardHeader>
</Card>`,
  chatFeedTemplate: `import { ChatComposer } from "@/components/ui/chat-composer";
import { ChatDateDivider, ChatFeed, ChatFeedBubble } from "@/components/ui/chat-feed";
import { MarkdownRenderer } from "@/components/ui/markdown-renderer";

<div className="flex flex-col flex-1 min-h-0 overflow-hidden">
  <ChatFeed scrollKey={convId} followTrigger={messages.length}>
    <ChatDateDivider isoDate={msg.created_at} />
    <ChatFeedBubble surface="outbound" messageId={msg.id} timestamp={msg.created_at}>
      <MarkdownRenderer content={msg.content} variant="default" />
    </ChatFeedBubble>
    <ChatFeedBubble surface="inbound" messageId={reply.id} timestamp={reply.created_at}>
      <MarkdownRenderer content={reply.content} variant="default" />
    </ChatFeedBubble>
  </ChatFeed>

  <ChatComposer
    entityKey={convId}
    onSend={(text) => handleSend(text)}
    isSending={isSending}
    onStop={handleStop}
  />
</div>`,
};
