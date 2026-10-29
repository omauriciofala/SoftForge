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
      "Contrato oficial de UI/UX do SoftForge para desenvolvedores e agentes autônomos, sincronizado com o arquivo DESIGN.md na raiz do projeto.",
  },
  {
    id: "cores-tokens",
    title: "Cores, Tokens & Status",
    groupId: "fundamentos",
    summary:
      "Paleta semântica dinâmica (--sf-color-primary, --sf-radius), reflexo em tempo real do módulo /temas e regras de uso restrito de <StatusBadge />.",
  },
  {
    id: "tipografia-icones",
    title: "Tipografia & Ícones",
    groupId: "fundamentos",
    summary:
      "Escala tipográfica Inter + JetBrains Mono, alinhamento numérico para tabelas e catálogo pesquisável de ícones @tabler/icons-react.",
  },
  {
    id: "formularios-inputs",
    title: "Formulários & Inputs",
    groupId: "formularios",
    summary:
      "Controles de entrada canônicos: <Input />, <ClearableInput /> com botão rápido (×), <MaskedInput /> (DD/MM/AAAA, CPF/CNPJ, Telefone, CEP, R$, LPU) e Textarea.",
  },
  {
    id: "selects-switches",
    title: "Selects (Lupa) & Switches",
    groupId: "formularios",
    summary:
      "Dropdown pesquisável <SearchableSelect /> com lupa integrada, limpeza rápida e subtítulos, além de <Switch /> moderno acessível e checkboxes.",
  },
  {
    id: "upload-midia",
    title: "Anexos, Upload & Paste",
    groupId: "formularios",
    summary:
      "Padrão de upload polimórfico com colagem direta via Ctrl+V, Drag & Drop, fila múltipla, miniatura WebP e ferramenta de recorte (Crop).",
  },
  {
    id: "botoes-acoes",
    title: "Botões & Menu Kebab",
    groupId: "componentes",
    summary:
      "Variantes de <Button /> (CVA) e o menu contextual canônico <ActionMenu /> (32x32px sem caret) com regra obrigatória de Ícone + Rótulo textual.",
  },
  {
    id: "topos-filtros",
    title: "Topos & Barra de Filtros",
    groupId: "componentes",
    summary:
      "Cabeçalhos canônicos <PageHeader />, <ListingHeader /> e barra <ListingFilters /> com abas segmentadas, contadores, busca com lupa e Kebab global.",
  },
  {
    id: "tabelas-grids",
    title: "Tabelas & Grids Canônicas",
    groupId: "componentes",
    summary:
      "Container <DataTableCard /> com coluna de ações fixa à esquerda (w-12), Zebra Striping suave, linha ativa em amarelo (.row-active), paginação externa e <EmptyState />.",
  },
  {
    id: "modais-feedback",
    title: "Cards, Alertas & Modais",
    groupId: "componentes",
    summary:
      "Cabeçalhos de cards operacionais padronizados, alertas contextuais fixos sem botão flutuante desalinhado e diálogos modais acessíveis.",
  },
  {
    id: "inventario-telas",
    title: "Inventário de Fatias & Rotas",
    groupId: "governanca",
    summary:
      "Mapeamento automático em tempo real das fatias verticais instaladas via registry.tsx, exibindo slugs canônicos, aliases e classificação Core vs. Addon.",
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

- **Busca ou Texto Limpável (\`<ClearableInput />\`):** Exibe ícone opcional à esquerda e botão rápido \`×\` à direita **apenas quando há valor preenchido**, devolvendo o foco ao input ao limpar.
- **Datas (\`<MaskedInput mask="date" />\` — \`DD/MM/AAAA\`):** **É estritamente proibido usar \`<input type="date">\` nativo do navegador.** Sempre utilize máscara \`DD/MM/AAAA\` (\`maxLength={10}\`, \`font-mono\`) ou \`mask="datetime"\` (\`DD/MM/AAAA HH:mm\`).
- **Documentos, Moeda e Códigos (\`<MaskedInput mask="cpf_cnpj | phone | cep | currency | lpu" />\`):** Formatação automática em tempo real; para \`currency\` (\`R$\`) e \`lpu\` (\`0.0.00\`), aplique alinhamento à direita e tipografia \`font-mono\`.
- **Select com Busca (\`<SearchableSelect />\`):** Exibe ícone de lupa (\`🔍\`), filtro instantâneo por digitação, botão \`×\` para limpar seleção e suporte a subtítulo por opção (sem badges).
- **Alternador Booleano (\`<Switch />\`):** Switch moderno acessível (\`role="switch"\`, \`aria-checked\`) com suporte a rótulo e descrição lateral.
- **Anexos, Imagens e Paste (\`<EntityAttachments />\` / \`AttachmentModal\`):** Suporte nativo a colagem da área de transferência (\`Ctrl+V\`), *Drag & Drop*, fila múltipla, miniatura WebP e recorte (*Crop*) integrado.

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
  - **Recolhimento Padronizado (\`IconLayoutSidebarLeftCollapse\` / \`IconLayoutSidebarLeftExpand\`) e Menu de Apps na Topbar (\`<AppLauncher />\` — \`IconGridDots\`):** O botão para colapsar/expandir a Sidebar Principal (\`softforge_primary_sidebar_collapsed\`) fica posicionado no início da **Topbar** (à esquerda do Breadcrumb), deixando o topo da Sidebar dedicado exclusivamente à marca/logo; a Sub-Sidebar (\`softforge_secondary_sidebar_collapsed\`) mantém seu próprio botão de recolher/expandir no cabeçalho. No bloco direito da Topbar fica o **Menu de Apps (\`<AppLauncher />\`)** acionado pelo ícone de ladrilho (\`IconGridDots\` ou atalho \`Ctrl+K\` / \`⌘K\`), abrindo um Popover com caixa de pesquisa (\`<ClearableInput />\`) e grade de 3 colunas com os aplicativos do sistema.
  - **Tamanhos Oficiais de Fonte nos Menus Laterais:** A Sidebar Principal utiliza **\`14px\` (\`text-sm\`, ícone \`18px\`)** nos itens de navegação, e a Sub-Sidebar Contextual utiliza **\`13px\` (\`text-[13px]\`, ícone \`15px\`)** nos itens e **\`10px\` (\`text-[10px] font-bold uppercase tracking-wider\`)** nos rótulos de grupo.
  - **Acomodação Vertical Responsiva Sem Scroll & Zero Badges:** Tanto a Sidebar Principal quanto a Sub-Sidebar possuem densidade vertical adaptativa (\`[@media(max-height:860px)]:py-1\`) para caberem 100% na altura disponível sem barra de rolagem e **nunca utilizam Badges** nos itens de navegação.
- **Regra Global de Scroll no Sistema Inteiro e Quebra de Linha Natural:**
  - **Scroll Vertical Somente Quando Necessário:** Em todo o sistema (\`DashboardLayout\`, \`Projetos\`, \`Tarefas IA\`, \`Auditoria\`, \`Design.md\`, etc.), o scroll vertical da janela só deve existir quando o conteúdo real da página ultrapassar a altura da tela.
  - **Zero Scroll Artificial em Caixas Internas:** É proibido usar \`max-h-* overflow-y-auto\` em listas internas de cards, saídas de verificação ou logs, e toda caixa de texto ou código (\`<pre>\`, \`<code>\`, \`DESIGN.md\`) deve quebrar a linha normalmente com \`whitespace-pre-wrap break-words\`.
- **Topo de Página Padrão Tabler (\`<PageHeader />\` / \`<ListingHeader />\` com \`border-b pb-4\`):**
  - **Proibido encaixotar o PageHeader em Card (\`bg-card border rounded-lg\`) ou usar \`<h2>\` manuais avulsos:** 100% das \`*View.tsx\` em \`apps/web/src/features/\` devem utilizar obrigatoriamente \`<PageHeader />\` ou \`<ListingHeader />\`.
  - **Anatomia Canônica Tabler:** Renderizado diretamente sobre o fundo da página com divisor sutil inferior (\`border-b border-border pb-4\`), **sem \`pretitle\` acima do título**, contendo apenas \`title\` em \`<h1>\` (\`text-xl sm:text-2xl font-bold tracking-tight\`), \`subtitle\` discreto abaixo e slot de ações (\`actions\` / \`primaryActionLabel\`) à direita.
- **Barra de Filtros (\`<ListingFilters />\`):** Posicionada acima do \`<DataTableCard />\`, com abas segmentadas e contadores à esquerda, e \`<ClearableInput />\` + \`<ActionMenu />\` global à direita.
- **Tabela Canônica (\`<DataTableCard />\`):**
  1. Primeira coluna à esquerda fixa (\`w-12\`) exclusiva para \`<ActionMenu />\`.
  2. Zebra Striping suave e destaque em **amarelo suave** (\`.row-active\`) quando o menu Kebab da linha está aberto.
  3. Rodapé de paginação posicionado **do lado de fora** da moldura da tabela.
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
import { IconFolders, IconEdit, IconTrash } from "@tabler/icons-react";

<ListingHeader
  title="Catálogo de Projetos"
  subtitle="Gerenciamento padronizado com filtros segmentados e grid canônica"
  icon={<IconFolders size={18} />}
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
