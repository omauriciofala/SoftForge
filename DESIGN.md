# SoftForge — Design System & UI/UX Specification (`DESIGN.md`)

> **Fonte Única de Verdade Visual para Desenvolvedores e Agentes de IA (`Antigravity` & `Hermes`)**  
> **Vitrine Interativa ao Vivo:** `/design-system` (`apps/web/src/features/design_system/DesignSystemView.tsx`)  
> **Painel do Operador (White-Labeling por Tenant):** `/temas` (`apps/web/src/features/themes/ThemesView.tsx`)

---

## 1. Separação Arquitetural: `/temas` (Operador) vs. `/design-system` (Engenharia & Agentes)

1. **`/temas` (Opções do Tema — Operador do Workspace) & `/conta/perfil` (Preferência Individual da Sessão):**
   - `/temas` é destinado ao administrador do tenant para configurar globalmente **Cor Primária**, **Intensidade do Arredondamento (`border-radius` de `0px` a `24px`)**, **Escala Global de Tipografia (`font_scale` de `85%` a `125%`)**, **Famílias de Fonte por Região**, **Logotipo** e **CSS Customizado**.
   - `/conta/perfil` permite que cada usuário ajuste sua própria **Escala Individual de Fontes (`preferred_font_scale` de `85%` a `125%`)** exclusivamente para a sua conta/sessão, sobrescrevendo o valor global de `/temas` (ou voltando a herdar com 1 clique).
   - Propaga instantaneamente as variáveis CSS universais (`--sf-color-primary`, `--sf-radius`, `--sf-font-scale`, `--primary`, `--radius`) em todo o DOM.
2. **`/design-system` (`DESIGN.md` — Engenharia, Templates e UX/UI):**
   - Destinado aos desenvolvedores e agentes autônomos de IA para governar **componentes canônicos**, **contratos de formulários e inputs**, **templates de listagem/tabelas** e **regras de acessibilidade**.
   - Todo componente de `@/components/ui/` obedece automaticamente aos tokens definidos em `/temas` (ex.: se o operador escolher `0px` em `/temas`, todos os botões, inputs, cards e modais ficam 100% retos sem alterar uma linha de código).

---

## 2. Regras Inegociáveis de Tokens e Cores

- **Proibição de Cores Fixas Arbitrárias:** NUNCA utilize cores hardcoded (`bg-blue-600`, `#1abb9c`, `#2A3F54`) para elementos estruturais ou ações primárias. Utilize sempre os tokens semânticos do tema:
  - `bg-primary text-primary-foreground` (Ação primária do tenant)
  - `bg-card text-card-foreground border-border` (Superfícies e containers)
  - `bg-muted text-muted-foreground` (Fundos secundários, cabeçalhos de tabela e estados neutros)
  - `bg-destructive text-destructive-foreground` (Exclusão e erros críticos)
- **Regra Pétrea sobre Uso de Badges (`<StatusBadge />` / `<Badge />`) — Opt-In Estrito:**
  - **PROIBIÇÃO ABSOLUTA EM SIDEBARS, MENUS E CABEÇALHOS:** NUNCA utilize Badges ou pílulas decorativas em Sidebars (`DashboardLayout`), Sub-Sidebars (`SecondarySidebar`), Topbar, Menus/Selects (`SearchableSelect`, `ActionMenu`), `PageHeader` ou `CardHeader`.
  - **USO EXCLUSIVO SOB PEDIDO EXPLÍCITO:** O componente `<StatusBadge />` existe apenas para quando o usuário **pedir explicitamente** um indicador de status (ex.: na coluna `Status` de uma tabela). Agentes e desenvolvedores nunca devem espalhar badges decorativos pelo site sem necessidade.

### 2.1 Matriz Oficial de Tipografia e Tamanho de Fontes/Ícones (Padrão Tabler)

| Componente / Região da UI | Tamanho (`px` / `rem`) | Ícone `@tabler/icons-react` | Classe Tailwind Oficial |
| :--- | :--- | :--- | :--- |
| **`PageHeader` — Título Principal (`<h1>`)** | `20px–24px` (`1.25rem–1.5rem`) | — (Sem ícone duplicado) | `text-xl sm:text-2xl font-bold tracking-tight text-foreground truncate` |
| **`PageHeader` — Subtitle Descritivo (1 Linha, máx. ~60 chars)** | `12px–14px` (`0.75rem–0.875rem`) | — | `text-xs sm:text-sm text-muted-foreground truncate` |
| **Sidebar Principal (`DashboardLayout.tsx` — Menu)** | **`14px` (`0.875rem`)** | **`18px` (`stroke 1.7 / 2.0`)** | `text-sm` (`font-semibold` quando ativo) |
| **Sidebar Principal (`DashboardLayout.tsx` — Título de Seção)** | `10px` (`0.625rem`) | — | `text-[10px] font-bold uppercase tracking-wider text-muted-foreground/85` |
| **Sub-Sidebar Contextual (`secondary-sidebar.tsx` — Itens)** | **`13px` (`0.8125rem`)** | **`15px` (`stroke 1.7 / 2.0`)** | `text-[13px]` (`font-semibold` quando ativo) |
| **Sub-Sidebar Contextual — Rótulo de Grupo** | `10px` (`0.625rem`) | — | `text-[10px] font-bold uppercase tracking-wider text-muted-foreground/85` |
| **Topbar Global — Breadcrumb Ativo** | `14px` (`0.875rem`) | `16px` (`stroke 1.8`) | `text-sm font-semibold text-foreground` |
| **`CardHeader` / Modal — Título de Seção** | `14px–16px` (`0.875rem–1rem`) | `16px–18px` | `text-sm sm:text-base font-bold text-foreground` |
| **Rótulos de Campos de Formulário (`<label>`)** | **`12px` (`0.75rem`) • Regular (`400`)** | — | **`text-xs font-normal text-muted-foreground`** (Sem negrito e sem `uppercase`) |
| **Inputs, Selects & Botões Operacionais** | `12px–14px` (`0.75rem–0.875rem`) | `14px–16px` | `text-xs sm:text-sm font-medium` |
| **`DataTableCard` — Cabeçalho (`<th>`)** | `11px` (`0.6875rem`) | — | `text-[11px] font-bold uppercase tracking-wider text-muted-foreground` |
| **`DataTableCard` — Células (`<td>`)** | `12px–13px` (`0.75rem–0.8125rem`) | `15px` (Kebab `28x28px`) | `text-xs text-foreground` |
| **Monospace Técnico (`#001`, Datas, Moeda, LPU)** | `11px–12px` (`0.6875rem–0.75rem`) | — | `font-mono text-xs font-semibold text-primary` |

### 2.2 Famílias de Fonte por Região (`/temas/tipografia`)

O operador do workspace escolhe a família de fonte de **4 regiões independentes**. Cada região consome uma variável CSS universal e aceita o mesmo catálogo (Inter, System UI, Victor Mono, Monospace):

| Região | Variável CSS | Classes utilitárias | Onde se aplica |
| :--- | :--- | :--- | :--- |
| **Corpo / Global** | `--sf-font-family` | `font-sans` | `body`, textos corridos, tabelas, formulários e cards |
| **Menus & Navegação** | `--sf-font-family-menu` | `font-menu` | `nav`, `aside`, sidebar principal, sub-sidebar, abas e breadcrumbs |
| **Títulos & Destaques** | `--sf-font-family-heading` | `font-heading` | `h1`–`h6`, títulos de página, cards e modais |
| **Código & Dados** | `--sf-font-family-mono` | `font-mono` | IDs, timestamps, moeda, blocos de código e terminal |

- **Precedência:** `tokens_override.typography` do workspace > padrão do manifesto do tema. A escala global (`--sf-font-scale`) continua independente e multiplica os tamanhos.
- **Carregamento:** as fontes são self-hosted via `@fontsource` (Inter e Victor Mono), sem requisições a terceiros. As fontes nativas (System UI e Monospace) não exigem download.
- **Backend:** `FONT_FAMILY_CATALOG` em `apps/api/src/slices/themes/service.py` valida as stacks contra o catálogo antes de persistir; o frontend espelha o catálogo em `apps/web/src/features/themes/fontCatalog.ts`.

---

## 3. Formulários, Inputs e Controles de Entrada (`@/components/ui/`)

| Necessidade | Componente Canônico Obrigatório | Regras Estritas de UX/UI |
| :--- | :--- | :--- |
| **Rótulos de Campos (`<label>`)** | `<label className="text-xs font-normal text-muted-foreground">` | **Proibido negrito (`font-semibold` / `font-bold`) ou `uppercase` em labels de formulário.** Use peso regular (`400`) e tom suavizado (`text-muted-foreground`) para leitura leve, dando protagonismo ao valor preenchido no input (`text-foreground`). |
| **Busca ou Texto Limpável** | `<ClearableInput />` | Exibe ícone opcional à esquerda e botão rápido `×` à direita **apenas quando há valor preenchido**, devolvendo o foco ao input ao limpar. |
| **Quantidades e Campos Numéricos (`QTD`, Saldos, Metragens, Contadores)** | `<ClearableInput type="number" />` ou `<ClearableInput inputMode="decimal" />` | **PROIBIÇÃO ABSOLUTA DE SETAS DE INCREMENTO/DECREMENTO (`▲`/`▼` spinners):** Em todo o sistema, campos numéricos funcionam **exclusivamente por digitação direta** como um campo normal, sem setas laterais para aumentar/reduzir valor (`-webkit-appearance: none` / `-moz-appearance: textfield`) e sem alterar valores por setas `↑`/`↓` do teclado ou rolagem do mouse (`wheel`). |
| **Datas (`DD/MM/AAAA`)** | `<MaskedInput mask="date" />` | **É proibido usar `<input type="date">` nativo do navegador.** Sempre use máscara `DD/MM/AAAA` (`maxLength={10}`, `font-mono`) ou `mask="datetime"` (`DD/MM/AAAA HH:mm`). |
| **Documentos, Moeda e Códigos** | `<MaskedInput mask="cpf_cnpj \| phone \| cep \| currency \| lpu" />` | Formatação automática em tempo real; para `currency` (`R$`) e `lpu` (`0.0.00`), aplique alinhamento numérico e tipografia `font-mono`. |
| **Select com Busca (Lupa)** | `<SearchableSelect />` | Exibe ícone de lupa (`🔍`), filtro instantâneo por digitação, botão `×` para limpar seleção e suporte a subtítulo por opção (sem badges). Proibido `<select>` nativo em listas com mais de 7 itens. |
| **Alternador Booleano** | `<Switch />` | Switch moderno acessível (`role="switch"`, `aria-checked`) com suporte a rótulo e descrição lateral. |
| **Anexos, Imagens e Paste** | `<EntityAttachments />` / `AttachmentModal` | Suporte nativo a colagem da área de transferência (`Ctrl+V`), *Drag & Drop*, fila múltipla, miniatura WebP e recorte (*Crop*) integrado. |
| **Formatação Markdown (GFM)** | `<MarkdownRenderer />` (`@/components/ui/markdown-renderer`) | Obrigatório para renderizar respostas de IA (`/inicio`), instruções/notas de tarefas (`/tarefas`), trechos RAG (`/conhecimento`) e documentação técnica. Suporta GFM (títulos, negrito/itálico, listas, tabelas, citações, links seguros e blocos de código com botão `Copiar`) sem `dangerouslySetInnerHTML`. |
| **Janelas Modais & Modal de Tela Cheia (`100vw × 100vh`)** | `<Modal />` (`@/components/ui/modal`) | Renderizado via React Portal (`createPortal(..., document.body)`) com bloqueio de scroll de fundo, fechamento via tecla `Esc` e tamanhos `sm \| md \| lg \| xl \| full`. O modo `size="full"` abre em **Tela Cheia (`100vw × 100vh`)** ocupando toda a área do navegador (com botão opcional de Restaurar/Maximizar no cabeçalho, `subHeader` fixo para filtros/busca e `footer` fixo), ideal para lançamentos operacionais amplos (ex.: Lançar Contagem em `/app/suprimentos/inventario`) que exigem exibir nomes de materiais em uma única linha sem quebra. |
| **Feed de Chat & Composer Docked (`/design/feed-chat`)** | `<ChatFeed />`, `<ChatFeedBubble />`, `<ChatComposer />` (`@/components/ui/chat-feed`, `chat-composer`, `chat-accessibility`) | Obrigatório para telas de conversação (`ai_chat`, entrevistas e suporte; proibição de `<Card>` encaixotando chat + `<textarea>` avulsa). Usa viewport travado (`isFixedViewportApp` no `DashboardLayout`), header fixo, feed `bg-muted/10` com bolha do usuário em pastel suave (`bg-primary/10 dark:bg-primary/20` + `<MarkdownRenderer variant="default" />`), bolha de resposta em `bg-card` **sem avatar repetido**, `<ChatDateDivider />`, carimbo clicável `DD/MM/AA - HH:MM`, auto-scroll inteligente com botão flutuante `"Ir para o final"`, `<ChatComposer />` auto-expansível com rascunho em memória por `entityKey` e acessibilidade compartilhada `--sf-chat-font-size` (`11px–20px`, padrão `13px`) via `<ChatFontAccessibilityControl />`. |

---

## 4. Botões (`<Button />`) e Menus de Ação (`<ActionMenu />`, `<ChevronActionMenu />` & `<ColumnSelector />`)

1. **Hierarquia de Botões (`<Button />`) e Regra de Uma Única Palavra (Zero Redundância):**
   - **Prioridade para Uma Única Palavra em Botões e Ações:** Rótulos de `<Button />` e `<ActionMenuItem />` devem priorizar **apenas uma palavra concisa** (ex.: `Recortar`, `Girar`, `Original`, `Aplicar`, `Cancelar`, `Salvar`, `Excluir`, `Renomear`, `Baixar`, `Copiar`, `Substituir`, `Visualizar`, `Editar`, `Compartilhar`, `Duplicar`, `Mover`, `Restaurar`). **É estritamente proibido** adicionar traduções/atalhos redundantes entre parênteses (`Recortar (Crop)`, `Original (Esc)`), barras duplas (`Visualizar / Detalhes`, `Editar Texto / Código`) ou repetir o substantivo óbvio (`Substituir Arquivo`, `Aplicar Recorte`, `Renomear Pasta`).
   - **Regra Pétrea de Persistência (`Salvar` + Atalho Universal `Ctrl + S` / `⌘S`):** Sempre que houver botão de persistência de formulário (criação ou edição em páginas, cards, modais ou drawers), o rótulo visível **DEVE** ser exclusivamente **`Salvar`** (e **`Salvando...`** durante submissão). É **estritamente proibido** usar `"Salvar Alterações"`, `"Salvando Alterações..."` ou `"Salvar <Substantivo>"` (ex.: `"Salvar Material"`, `"Salvar Unidade"`, `"Salvar Grupo"`). O componente `<Button />` injeta automaticamente o tooltip `title="Salvar (Ctrl + S)"` e o atributo `data-sf-save-button="true"`, e o interceptador global (`useGlobalSaveShortcut` / `triggerGlobalSaveShortcut`) captura `Ctrl + S` (`Cmd + S`) em todo o sistema acionando prioritariamente: **1º)** o formulário/seção do elemento focado, **2º)** o Modal/Drawer aberto no topo da pilha ou **3º)** a View ativa.
   - **Ação Primária (`variant="default"`):** Máximo de 1 botão primário principal por topo de seção/modal, sempre acompanhado de ícone semântico à esquerda.
   - **Ações Secundárias e Filtros (`variant="outline"` ou `variant="secondary"`):** Para exportação, limpeza, paginação e ações auxiliares.
2. **Menus de Ação Canônicos (`<ActionMenu />`, `<ChevronActionMenu />`, `<ColumnSelector />` e `<ActionMenuItem />` — `/design/menus-acao`):**
   - **Menu Kebab (`<ActionMenu />`):** Gatilho `⋮` quadrado `28x28px` (`h-7 w-7`) em linhas de tabela e cabeçalhos (assumindo `32x32px` dentro de `<ListingFilters />`), borda suave `border-border`, sempre visível, obrigatório para tabelas (`<DataTableCard />`), filtros e cabeçalhos.
   - **Menu de Seta (`<ChevronActionMenu />`):** Gatilho `⌄` compacto de canto (`placement="corner"` ou `inline`), com suporte a `revealOnHover` (fallback legível em touch) e `surface="media"` (pill translúcida de alto contraste sobre fotos e miniaturas de PDF), obrigatório para bolhas de chat e cartões contextuais de mídia/documento.
   - **Menu de Colunas (`<ColumnSelector />`):** Gatilho base `28x28px` (`h-7 w-7`, `<IconColumns size={15} />`) que assume automaticamente `32x32px` dentro de `<ListingFilters />` (`.sf-listing-filters`) e `36x36px` (`h-9 w-9`) dentro de `<PeriodListingFilters />` (`.sf-period-listing-filters`), acoplado a `<DataTableCard />` via `tableKey` (Seção 6.4), renderizado em Portal (`useActionMenuPortal`) com marcação/ocultação de colunas, reordenação (`↑`/`↓` e *drag-and-drop*), trava de colunas fixas e ações rápidas **`"Mostrar todas"`** (quando houver colunas ocultas, preservando a ordem atual) e **`"Restaurar"`**.
   - **REGRA PÉTREA 1 (Ícone + Rótulo Obrigatórios):** Todo `<ActionMenuItem />` **DEVE** conter obrigatoriamente um ícone temático à esquerda **E** um rótulo textual descritivo visível à direita (ex.: `"Visualizar"`, `"Editar"`, `"Responder"`, `"Baixar"`, `"Excluir"`). É estritamente proibido criar itens de menu contendo apenas ícone sem texto.
   - **REGRA PÉTREA 2 (Renderização em Portal `position: fixed` + Auto-Flip Sem Gerar Scroll na Grid):** `<ActionMenu />`, `<ChevronActionMenu />` e `<ColumnSelector />` **DEVEM** renderizar seus painéis via React Portal (`createPortal(..., document.body)`) usando o motor compartilhado (`useActionMenuPortal`) com posicionamento `fixed` calculado a partir do gatilho (`getBoundingClientRect()`) e **inversão automática para cima** quando próximo ao limite inferior da janela, nunca gerando barra de rolagem interna na grid ou cortando menus em bolhas.

---

## 5. Sub-Sidebar Contextual do Shell (`<SecondarySidebar />`), Topos e Filtros (`58px` / `60px` / `64px`)

0. **Sidebar Principal & Sub-Sidebar Contextual Responsivas (`<SecondarySidebar />` / `FEATURE_META.subNav`):**
   - **Limite Superior na Topbar Existente:** A Sidebar Principal (`w-60` expandida / `w-14` colapsada, `sticky top-0 h-screen`) vai do topo ao rodapé da janela à esquerda; a Topbar (`h-12 sticky top-0`) estende-se da Sidebar Principal até a borda direita da tela; e a **Sub-Sidebar (`<SecondarySidebar />`) fica posicionada abaixo da Topbar existente** (`sticky top-12 h-[calc(100vh-3rem)]`), fora da área de conteúdo (`<main>`), entre a Sidebar Principal e `<main>`.
   - **Recolhimento Exclusivo na Sidebar Principal (`IconLayoutSidebarLeftCollapse` / `IconLayoutSidebarLeftExpand`), Sub-Sidebar Fixa & Limpa, e Menu de Apps na Topbar (`<AppLauncher />` — `IconGridDots`):**
     - O botão para colapsar/expandir a Sidebar Principal (`softforge_primary_sidebar_collapsed`) fica no início da **Topbar** (à esquerda do Breadcrumb). O Breadcrumb da Topbar só exibe o nome do Workspace quando a Sidebar Principal está colapsada (evitando repetir o nome já visível no seletor da Sidebar).
     - **Breadcrumb Canônico na Topbar & Proibição de Botão Voltar na Área de Conteúdo:** Todos os níveis ancestrais do Breadcrumb na Topbar (`ZONA 2.1`, incluindo headers dedicados como a Vitrine Pública `Skills Hub`) são links clicáveis (`<a>` com `hover:underline` e navegação SPA), unificando rótulos consecutivos idênticos (`Slice.label === SubItem.title`, sem repetir `"Skills › Skills"`), publicando sub-rotas profundas via `useBreadcrumbTrail` (`@/core/router/breadcrumb`) com apenas a folha ativa em `font-semibold text-foreground` (`aria-current="page"`). É **estritamente proibido** renderizar botões `"← Voltar"` na área de conteúdo (`<main>` / `<PageHeader />`).
     - A **Sub-Sidebar (`<SecondarySidebar />` e Sub-Sidebar do `/inicio`)** é **sempre fixa (`w-56` / `w-60`), sem botão de recolher, sem cabeçalho redundante de título/ícone/slug (`/inicio • 0 salvas`) e sem rodapé de URL (`/tarefas/todas`)**, iniciando diretamente na ação/busca do topo e lista de itens.
     - No bloco direito da Topbar fica o **Menu de Apps (`<AppLauncher />`)** acionado pelo ícone de ladrilho (`IconGridDots` ou `Ctrl+K` / `⌘K`).
     - **Hierarquia em 2 Níveis (`App` vs `Slice`):** O `<AppLauncher />` exibe na grade visual de 4 colunas os **Aplicativos Macro (`APP_CATALOG`, ex.: `SoftForge`, `Conversa`, `Terminal`)**, que abrem em **nova aba (`target="_blank"`)** na rota dedicada `/app/<app_slug>/<slice_slug>` (ou `/<slice_slug>` para o App `core`), enquanto a busca `Ctrl+K` pesquisa globalmente tanto Apps quanto Slices internos. A Sidebar Principal exibe no Brand Header (`h-12`) a identidade do App ativo e lista **exclusivamente os Slices pertencentes àquele App (`appId`)**, compartilhando Login, Workspace, Tema e RBAC central (`/equipe`).
   - **Regra Pétrea de Minimalismo ("1 Função = 1 Lugar" & Zero Blocos Redundantes):** É estritamente proibido duplicar o mesmo botão, ação ou resumo em dois lugares da mesma tela (ex.: proibido colocar `+ Nova Conversa` ou `Configurar IA` na Sub-Sidebar e repetir no `<PageHeader />`; proibido colocar `Atualizar` no `<PageHeader />` e repetir no Kebab de `<ListingFilters />`; proibido criar cards/banners promocionais de "Criação Rápida" ou "Acesso Rápido" que repitam botões já existentes no `<ListingHeader />` ou dados já exibidos nos `<KpiCard />` e na listagem principal). Toda tela de listagem/visão geral segue diretamente a cadência enxuta: **`<ListingHeader />` → `<KpiGrid />` (4 Cards) → `<ListingFilters />` → `<DataTableCard />` / Grade**.
   - **Acomodação Vertical Responsiva Sem Scroll & Zero Badges:** Tanto a Sidebar Principal quanto a Sub-Sidebar possuem densidade vertical adaptativa (`[@media(max-height:860px)]:py-1`) para caberem 100% na altura disponível sem barra de rolagem e **nunca utilizam Badges** nos itens de navegação.
   - **Seções Semânticas por Objetivos na Sidebar Principal (`ZONA 1.3` — `sidebarSection`):** Apps com menus densos agrupam seus Slices por valor semântico de objetivos via `sidebarSection` em `FEATURE_META`. Na Sidebar expandida (`w-60`), os rótulos de seção são fixos sempre abertos (`10px font-bold uppercase tracking-wider text-muted-foreground/85`, sem acordeão para manter 1 clique direto); na Sidebar recolhida (`w-14`), os ícones `32x32` fluem em lista contínua sem títulos nem divisores horizontais.
   - Qualquer fatia vertical ativa a Sub-Sidebar declarando `subNav: SubNavGroup[]` em seu `FEATURE_META`.
1. **Regra Global de Scroll no Sistema Inteiro, `color-scheme` Sincronizado e Scrollbars Adaptativas:**
   - **Scroll Vertical Somente Quando Necessário:** Em todo o sistema (`DashboardLayout`, `Projetos`, `Tarefas`, `Auditoria`, `Design.md`, etc.), o scroll vertical da janela só deve existir quando o conteúdo real da página ultrapassar a altura da tela.
   - **Zero Scroll Artificial em Caixas Internas:** É estritamente proibido aplicar `max-h-* overflow-y-auto` em listas internas de cards, saídas de verificação ou logs, e toda caixa de texto ou código (`<pre>`, `<code>`, `DESIGN.md`) deve quebrar a linha normalmente com `whitespace-pre-wrap break-words`.
   - **`color-scheme` Nativo & Scrollbars Semânticas Finas (`apps/web/src/index.css`):** O modo de cor (`light` em `:root` e `dark` em `.dark`) mantém `document.documentElement.style.colorScheme` sincronizado no boot (`index.html`) e em runtime (`colorMode.ts`), e estiliza scrollbars globalmente em `@layer base` com largura/altura fina (`8px`, sem setinhas `::-webkit-scrollbar-button`), trilho transparente e thumb arredondado baseado nos tokens semânticos (`--scrollbar-thumb`, `--scrollbar-thumb-hover`, `--scrollbar-thumb-active` derivados de `--muted-foreground`), com fallback Firefox encapsulado em `@supports not selector(::-webkit-scrollbar)` e preservando elementos que ocultam scrollbar explicitamente (`[scrollbar-width:none]` / `[&::-webkit-scrollbar]:hidden`).
2. **Topo de Página Padrão Tabler (`<PageHeader />` e `<ListingHeader />` com `border-b pb-4`):**
   - **Proibido encaixotar o PageHeader em Card (`bg-card border rounded-lg`) ou criar cabeçalhos `<h2>` manuais avulsos:** Todas as `*View.tsx` em `apps/web/src/features/` devem utilizar obrigatoriamente `<PageHeader />` ou `<ListingHeader />` de `@/components/ui/page-header` (exceto views de canvas imersivo `customShellLayout: true` como `/inicio`, onde o canvas de chat abre 100% limpo sem `<PageHeader />`).
   - **Anatomia Canônica Minimalista (Sem `pretitle` e Sem `icon` Duplicado):** Renderizado diretamente sobre o fundo da página com divisor sutil inferior (`border-b border-border pb-4`).
     - **Lado Esquerdo:** `title` em `<h1>` (`text-xl sm:text-2xl font-bold tracking-tight text-foreground truncate`) **sem ícone ao lado** (pois o ícone do módulo já reside na Sidebar Principal), e **`subtitle` conciso sempre em 1 linha (`text-xs sm:text-sm text-muted-foreground truncate`, máximo de ~60 caracteres)**.
     - **Lado Direito:** Slot de ações e botões contextuais exclusivos da página (`actions` / `primaryActionLabel`), sem botões de navegação redundantes para outras rotas da Sidebar.
     - **Botão Hambúrguer Canônico do Drawer na Barra de Abas (`ZONA 2.2` — `IconMenu2`) e `<SliceSettingsDrawer />`:** É **proibido** renderizar botão de engrenagem ou montar `<SliceSettingsDrawer />` dentro das páginas (`PageHeader`, `ListingHeader` ou views imersivas). O gatilho do Drawer lateral direito (`ZONA 5`) é o **botão hambúrguer (`IconMenu2`) integrado à extremidade direita da Barra de Abas (`ZONA 2.2`, sempre visível, `h-full w-10 border-l`, fora do scroll horizontal das abas)** no desktop e no canto direito do header do `MobileShell` no mobile, visível de forma contextual conforme o papel do usuário e a página ativa (`owner` nas telas padrão respeitando `hideSliceSettings`; todos os papéis em Home/Conversa/Grupos/IA; `owner` e `admin` em E-mail; `owner` em Terminal). O shell (`DashboardLayout`) centraliza o registro via `ShellDrawerProvider`/`ShellDrawerHost` (`@/components/ui/shell-drawer-context`).
     - **Modo Tela Cheia & Menu Kebab de Página (`<PageFullscreenMenu />` — Opt-In Interno à Página):** Desabilitado por padrão (`enableFullscreen = false`; retorna `null` se não habilitado explicitamente). Como elemento acessório da própria página, deve ser posicionado **dentro da área da página** (no canto superior direito do `<CardHeader />` ou cabeçalho interno da seção, nunca fora dos cards em `ZONA 4.1`). Exibe Menu Kebab `28x28` (`<ActionMenu align="right" />`) com **`Tela Cheia`** / **`Restaurar`** (`IconArrowsMaximize` / `IconArrowsMinimize`), **`Copiar link`**, **`Abrir em nova aba`** e slot opcional `menuItems`. Como a `ZONA 4` já opera em `w-full max-w-none`, quando o Modo Tela Cheia é ativado o shell oculta `ZONA 1`, `ZONA 2` (`ZONA 2.1` e `ZONA 2.2`) e `ZONA 3`, expandindo `<main>` *in-place* para `100vw × 100vh` (`fixed inset-0 m-0 z-[45]`, mantendo `px-6` e `w-full max-w-none`), exibindo botão rápido `Restaurar` ao lado do Kebab e permitindo saída com **`Esc`**. (Atualmente habilitado apenas em `/design/wireframe`.)
   - Em módulos com Sub-Sidebar (`<SecondarySidebar />`, como `/design-system` e `/equipe`), renderize um **único `<PageHeader />`** exibindo a seção ativa, sem empilhar cards de título duplicados abaixo.
3. **Barra de Filtros de Listagem (`<ListingFilters />` & `<PeriodListingFilters />`):**
   - Posicionada **imediatamente abaixo** do `<ListingHeader />` e **acima** do `<DataTableCard />` ou da grade de cards (nunca aninhada dentro do card da tabela).
   - **Uniformidade estrita de altura:** Todos os controles dentro de `<ListingFilters />` (`ClearableInput`, `SearchableSelect`, `<select>` nativo, abas segmentadas, `<ViewModeToggle />`, `<ColumnSelector />` e `kebabMenu`) possuem altura uniforme de **`32px` (`h-8`)** alinhada aos botões do `<ListingHeader />`. Já em `<PeriodListingFilters />`, todos os controles da linha principal (Período, Pesquisa, `SearchableSelect`, `Mais filtros` e `<ColumnSelector className="h-9 w-9" />`) possuem altura uniforme de **`36px` (`h-9`)**.
   - **Lado Esquerdo:** Abas de atalho segmentadas `h-8` com contador (`Todas (42)`, `Ativas (38)`, `Pendentes (4)`).
   - **Lado Direito:** `<ClearableInput />` de busca rápida com lupa, filtros complementares, alternador opcional `<ViewModeToggle />` (`viewMode` + `onViewModeChange`, ocultando `<ColumnSelector />` automaticamente em modo `"grid"`), `<ActionMenu />` (Kebab) para ações globais (Exportar CSV/PDF, Atualizar) e `<ColumnSelector />` em modo `"list"`.
4. **Cabeçalho de Card Operacional (`<CardHeader />`):**
   - Em painéis de detalhes e widgets lado a lado, mantenha cabeçalhos compactos e alinhados horizontalmente, posicionando barras de progresso ou textos longos dentro do `<CardContent />`.

### 5.1 Wireframe Estrutural, Zonas e Cotas de Layout (Blueprint — `/design-system/wireframe`)

| Zona | Componente / Área do Esqueleto | Altura (`H`) | Largura (`W`) | Margens, Paddings e Gaps | Classes Tailwind Oficiais |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`ZONA 1`** | **Sidebar Principal (`<aside>`)** | `100vh` (`h-screen`) | `240px` (`w-60` exp.) / `56px` (`w-14` rec.) | Fixa no topo (`top-0`), borda direita `1px` | `sticky top-0 h-screen w-60 / w-14 border-r bg-card z-20` |
| **`ZONA 1.1`** | **Brand Header do App Ativo (Ícone + Nome do Módulo, sem subtítulo)** | `48px` (`h-12`) | `100%` da Sidebar | Padding H: `14px` (`px-3.5`) • Gap: `10px` (`gap-2.5`) | `h-12 border-b border-border px-3.5 flex items-center` |
| **`ZONA 1.2`** | **Seletor de Workspace (Alinhado à ZONA 2.2)** | `38px` (`h-[38px]`) | `100%` da Sidebar | Padding H: `10px` (`px-2.5`) • Select: `28px` (`h-7`) | `h-[38px] px-2.5 flex items-center border-b border-border bg-muted/30` |
| **`ZONA 1.3`** | **Navegação de Slices (`<nav>`)** | `flex-1` | `100%` da Sidebar | Container: `px-2 py-2 space-y-3.5` • Seção: `10px uppercase` • Item: `px-2.5 py-1.5` (`14px`) | `px-2 py-2 space-y-3.5 text-sm` (recolhida: lista contínua `px-2 py-1.5 space-y-0.5`) |
| **`ZONA 1.4`** | **Rodapé de Perfil & Sessão** | `~45px` | `100%` da Sidebar | Padding: `10px × 8px` (`px-2.5 py-2`) • Avatar: `28x28px` | `border-t border-border bg-muted/20 px-2.5 py-2` |
| **`ZONA 2`** | **Barra Superior (Topbar Global + Barra de Abas)** | `86px` (fixa: `48px` + `38px`) | `calc(100vw - ZONA 1)` | Container superior fixo (`--sf-shell-top-offset: 86px`) | `sticky top-0 z-40 w-full` |
| **`ZONA 2.1`** | **Topbar Global (`<header>`)** | `48px` (`h-12`) | `calc(100vw - ZONA 1)` | Padding H: `24px` (`px-6`) • Botões: `32x32px` (`h-8 w-8`) | `h-12 sticky top-0 z-40 border-b bg-card/95 px-6` |
| **`ZONA 2.2`** | **Barra de Abas (1ª aba [🏠 Home] + Abas da Sessão + Menu Hambúrguer Canônico `IconMenu2`)** | `38px` (`h-[38px]`) fixa | `calc(100vw - ZONA 1)` | Abas `flex-1` (`px-2`, `h-full`, `×` hover) • Botão hambúrguer fixo à direita (`w-10 h-full border-l`) fora do scroll horizontal | `h-[38px] sticky top-12 z-20 border-b bg-background flex items-stretch` (ativa: `bg-card` + linha `2px bg-primary`) |
| **`ZONA 3`** | **Sub-Sidebar Contextual (`<SecondarySidebar />`)** | `calc(100vh - 86px)` | `224px` (`w-56`) ou `0px` | Topo busca: `p-2.5` (`10px`) • Nav: `px-2 py-2.5 space-y-5` (itens sem ícone: `pl-4`, sem bolinhas) | `w-56 sticky top-[86px] h-[calc(100vh-86px)] border-r` |
| **`ZONA 4`** | **Área Útil Principal (`<main>`)** | `flex-1` (fluida) ou `100vh` (Tela Cheia) | `calc(100vw - ZONA 1 - ZONA 3)` ou `100vw` | Padding externo: `16px 24px 24px` (`px-6 pt-4 pb-6`) • Container: `w-full max-w-none` (100% horizontal • sem teto em ultrawide) | `relative flex-1` (normal) / `fixed inset-0 m-0 z-[45] h-screen w-screen overflow-y-auto` (Tela Cheia) |
| **`ZONA 4.1`** | **Topo de Ações (`<PageHeader />` / `<ListingHeader />`)** | `32px` (`h-8`) ou `0px` (sem ações) | `100%` do container | Sem título/subtítulo visíveis (`sr-only`) • Sem engrenagem • Exibe apenas `actions` à direita (`justify-end gap-2`) | `!mt-0 flex flex-wrap items-center justify-end gap-2 -mb-2` |
| **`ZONA 4.2`** | **Barra de Indicadores (`<KpiGrid />` / `<KpiCard />`)** | `~68px` | `100%` (`2` a `5` colunas) | Gap entre cards: `12px` (`gap-3`) • Card: `px-4 py-3` (`16px × 12px`) | `grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3` |
| **`ZONA 4.3`** | **Barra de Filtros (`<ListingFilters />`)** | `~48px` | `100%` do container | Padding: `14px × 8px` (`px-3.5 py-2`) • Busca: `h-8 w-64` (`32px × 256px`) | `rounded-lg border border-border bg-card px-3.5 py-2` |
| **`ZONA 4.4`** | **Tabela Canônica (`<DataTableCard />`) + Paginação** | Fluida | `100%` do container | 1ª Coluna Ações: `48px` (`w-12`) • Células: `py-2 px-3` • Paginação externa: `space-y-2.5` | `overflow-x-auto rounded-lg border border-border bg-card` |
| **`ZONA 5`** | **Menu Drawer Auxiliar (`<SliceSettingsDrawer />`)** | `100vh` (`inset-y-0`) | `512px` (`max-w-lg`) | Header: `px-5 py-4` • Body: `p-5 space-y-6` • Footer: `p-4` | `fixed inset-y-0 right-0 z-50 w-full max-w-lg border-l bg-card` |

- **Regra de Backdrop de Modais e Drawers (`fixed inset-0 m-0`):** Todo container de overlay (`fixed inset-0` ou `fixed inset-y-0`) renderizado dentro de views com `.space-y-*` deve conter `m-0` (reforçado globalmente em `index.css` por `.fixed.inset-0, .fixed.inset-y-0, [class*="space-y-"] > .fixed { margin-top: 0 !important; margin-bottom: 0 !important; }`), impedindo que o seletor `.space-y-* > :not([hidden]) ~ :not([hidden])` crie faixa sem escurecimento no topo da viewport.
- **Favicon Dinâmico por Módulo Aberto (`updateDocumentFavicon`):** O favicon da aba do navegador (`link[rel="icon"]`) reflete dinamicamente o ícone `@tabler/icons-react` do módulo ativo (`Pessoas` → `IconUsers`, `Finanças` → `IconCoins`, `Suprimentos` → `IconPackages`, `Conversa` → `IconMessages`, `Core` → ícone da fatia ativa) sobre badge `32x32` na cor `--primary` do tenant.
- **Indicador de Ambiente de Desenvolvimento na Topbar (`isDevelopmentEnvironment`):** Quando executado em domínio de desenvolvimento (`dev-*`, `dev.*` ou `localhost`), toda a faixa superior de `48px` / `h-12` — tanto o **Brand Header no topo da Sidebar Principal (`ZONA 1.1`)** quanto a **Topbar Global (`ZONA 2.1`)** — aplica fundo e borda em **laranja suave** (`bg-orange-100/95 border-orange-300/80`, preservando o mesmo tom laranja claro inclusive no modo escuro com textos e ícones escuros para contraste nítido) de ponta a ponta (`100%` da largura), todos os controles da Topbar (incluindo colapsar sidebar e seletor de idioma) possuem fundo transparente (`bg-transparent`) e exibe centralizado na Topbar o texto direto **`"Versão de Desenvolvimento"`** com `IconCode`, retornando automaticamente ao visual padrão (`bg-card/95`) ao ser promovido para produção via `/atualizar-produção`.


---

## 6. Tabelas e Grids Canônicas (`<DataTableCard />`)

1. **Coluna de Ações Fixa na Extremidade Esquerda (`w-12` / `50px`) com Ícone de Raio (`<IconBolt />`):**
   - A primeira coluna à esquerda (`<th>Ações</th>`) é reservada exclusivamente ao `<ActionMenu />` (Kebab `28x28px`), e seu cabeçalho é representado automaticamente por um ícone de raio pequeno (`<IconBolt size={13} />` com `<span className="sr-only">Ações</span>`) sem distorcer a altura padrão da linha de título.
2. **Zebra Striping Suave e Destaque em Cor Suave da Linha Ativa (`[data-row-active="true"]` / `.row-active`):**
   - Linhas de todas as tabelas canônicas (`.sf-canonical-table`) alternam sutilmente entre `bg-card` (ímpares) e `bg-muted/35` (pares), com hover em `bg-muted/65`.
   - Ao clicar no botão Kebab (`<ActionMenu />`) de qualquer linha, o `<ActionMenu />` marca automaticamente a `<tr>` com `data-row-active="true"`, destacando toda a linha em **amarelo suave** (`rgba(254, 243, 199, 0.85)` no modo claro / `rgba(120, 53, 15, 0.4)` no modo escuro) para posicionar o operador na leitura simples da tela.
3. **Rodapé de Paginação Externo ao Card da Tabela:**
   - A moldura com borda (`border-border`) fecha exatamente na última linha da tabela; o contador de registros e os botões de paginação fluem do lado de fora, logo abaixo do card.
4. **Seletor e Reordenador de Colunas Visíveis (`<ColumnSelector />`) — Obrigatório em Toda Grid:**
   - **REGRA PÉTREA:** Toda grade/tabela de listagem em `apps/web/src/features/` **DEVE** ser encapsulada em `<DataTableCard />` e expor obrigatoriamente o `<ColumnSelector />` (via `<ListingFilters />`, `<PeriodListingFilters />` ou diretamente na barra de ações/filtros acima da tabela).
   - Na extremidade direita da barra de filtros (`<ListingFilters />`, `<PeriodListingFilters />` ou barra de ferramentas da seção), exibe um botão quadrado `28x28px` (`h-7 w-7`, ícone `IconColumns` `15px`, alinhado ao `<ActionMenu />`) contendo apenas o ícone `IconColumns`.
   - **`<PeriodListingFilters />` (`@/components/ui/period-listing-filters`):** Bloco canônico de filtros para listagens baseadas em data/período (adotado em `/fin/pagar`, `/fin/receber`, `/fin/extrato`, `/fin/fluxo` e `/ia/tarefas/todas`), combinando seletor de período em menu vertical simples estilo Conta Azul (`Hoje`, `Esta semana`, `Este mês`, `Este ano`, `Últimos 30 dias`, `Últimos 12 meses`, `Todo o período` e `Período personalizado` com campos `<MaskedInput mask="date" />` em `DD/MM/AAAA` + mini calendário clicável em 2 cliques; setas `<`/`>` ativas apenas em Dia/Semana/Mês/Ano), busca, filtro primário opcional, popover `Mais filtros`, chips removíveis com `Limpar filtros`, faixa conectada de totalizadores (opcionais e clicáveis) e `<ColumnSelector />`.
   - Ao clicar, abre um popover permitindo marcar/desmarcar quais colunas serão exibidas, reordenar a sequência das colunas (via *drag-and-drop* ou setas `↑`/`↓`) mantendo as colunas fixas (`Ações` / `Seleção`) travadas, e restaurar o padrão com persistência automática no **banco de dados por usuário (`users.table_columns_config` via `GET /api/v1/auth/me` e `PUT /api/v1/auth/me/table-columns`)** + cache local.
5. **Ordenação Canônica de Colunas de Data (`▲` / `▼`):**
   - `<DataTableCard />` e `<ConfigurableTable />` detectam automaticamente colunas de data pelo rótulo canônico do `<th>` (`Data`, `Vencimento`, `Prazo`, `Prazo SLA`, `Atualizado em`, `Criado em`, `Emissão`, `Pagamento`, `Recebimento`, `Data da Baixa`, `Data & Horário`, `Ingresso`, etc., sem falso positivo para contadores numéricos como `Atualizados`) ou pela amostragem de células (`DD/MM/AAAA`, `DD/MM/AAAA HH:mm[:ss]`, `DD/MM/AA - HH:MM`, ISO `YYYY-MM-DD`).
   - Overrides explícitos suportados no `<th>`: `data-col-type="date"` (força detecção como data) e `data-sortable="true" | "false"` (habilita ou desabilita explicitamente); na `<td>`: `data-sort-value` (override determinístico de timestamp/ISO).
   - Cabeçalho `<th>` inteiro clicável com `aria-sort="ascending" | "descending" | "none"` e par de setinhas empilhadas sempre visíveis (`IconCaretUpFilled` / `IconCaretDownFilled` de `@tabler/icons-react`, `10px`), ambas em `text-muted-foreground/40` no neutro e seta ativa em `text-primary` com rótulo em `text-foreground`.
   - Ciclo efêmero em memória de **3 estados começando por Decrescente**: `Padrão (null)` → `Decrescente (mais recente)` → `Crescente (mais antiga)` → `Padrão (null)`. Células sem data (`""`, `"--"`, `"—"`, `"N/A"`, `"Sem prazo"`) permanecem **sempre no final** em ambos os sentidos, e células compostas (ex.: `Vencimento` + subtítulo `Baixa:`) ordenam pela **data principal**.
   - **Modo híbrido:** por padrão reordena automaticamente de forma estável o `<tbody>` (preservando `React.Fragment` / master-detail e projeção de colunas do `<ColumnSelector />`); em grids paginadas (ex.: `/ia/tarefas`), recebe `sort` e `onSortChange` para ordenar o conjunto completo antes de paginar.
6. **Estado Vazio (`<EmptyState />`):**
   - Quando não houver registros para o filtro atual, renderize `<EmptyState />` com ícone ilustrativo, título explicativo e botão de ação rápida (ex.: `Limpar Filtros` ou `+ Criar Primeiro Registro`).

---

## 7. Checklist Obrigatório para Agentes de IA

Antes de concluir qualquer nova fatia vertical ou tela em `apps/web/src/features/`:
- [ ] Todos os botões, cards e inputs respeitam `--sf-radius` e `--sf-color-primary` sem cores hardcoded?
- [ ] Campos de busca possuem botão rápido de limpeza (`<ClearableInput />`) e campos numéricos (`QTD`, saldos, contadores) operam exclusivamente por digitação direta, sem setas (`▲`/`▼` spinners) de aumentar/diminuir valor?
- [ ] Campos de data utilizam `<MaskedInput mask="date" />` (`DD/MM/AAAA`) em vez de `<input type="date">`?
- [ ] Listagens e grids utilizam obrigatoriamente `<DataTableCard />` + `<ColumnSelector />` (via `<ListingFilters />` ou `<PeriodListingFilters />`) para exibir e ordenar colunas, com paginação externa?
- [ ] A coluna de ações é a primeira à esquerda (`w-12`) com `<ActionMenu />` onde cada item possui **ícone + texto** e o menu abre em Portal (`position: fixed` com auto-flip para cima) sobreposto à grid sem gerar scroll?
- [ ] Caixas de texto, especificações (`DESIGN.md`) e blocos `<pre>` quebram linha normalmente (`whitespace-pre-wrap break-words`) e não usam scroll vertical/horizontal interno?
- [ ] Sidebars, Sub-Sidebars, Topbar, Menus, Selects, PageHeaders e CardHeaders estão **100% livres de Badges**, e qualquer `<StatusBadge />` foi usado apenas sob pedido explícito do usuário?
- [ ] Rótulos, botões, abas, colunas, KPIs e descrições são **curtos e diretos**, sem prolixidade e sem empilhar sinônimos com barra (ex.: usar `"P1 - Solicitante"`, `"P2 - Regional"`, `"P3 - Local Físico"`, nunca `"Central / Matriz"` ou `"Depósito Físico / Viatura"`), e todo botão de salvar utiliza exclusivamente **`Salvar`** (nunca `"Salvar Alterações"` ou `"Salvar <Substantivo>"`) com suporte automático a `Ctrl + S`?
- [ ] Se um novo componente universal foi criado em `@/components/ui/`, ele foi adicionado à vitrine interativa de `/design-system`?
