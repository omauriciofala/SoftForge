# 29. Design System Canônico (Padrão Tabler) & Auditoria Estática em Rust (`sf audit-design`)

> **Fonte Única da Verdade Visual:** `DESIGN.md` + `/:workspace/design-system` (`DesignSystemView.tsx`)  
> **Auditor Estático Nativo:** `./tools/sf-cli/target/release/sf audit-design` (execução em `< 5ms`)  
> **Personalização White-Label por Tenant:** `/:workspace/empresa` e `/:workspace/temas`

---

## 1. Separação Clara: `DESIGN.md` vs `/temas` e `/empresa`

No SoftForge, existem dois conceitos distintos e complementares:
1. **`/design-system` e `DESIGN.md` (Engenharia & Padrão Tabler):** Define a gramática visual obrigatória para todos os componentes e telas construídos por humanos ou agentes de IA.
2. **`/empresa` e `/temas` (Personalização White-Label do Tenant):** Permite que cada cliente/workspace configure identidade da empresa, tela de login split-screen, cor primária, raio de borda (`border-radius`), densidade e modo Claro/Escuro sem violar a estrutura dos componentes.

---

## 2. Regras Inegociáveis do Design System (`DESIGN.md`)

1. **Cabeçalhos de Página Desencaixotados (`<PageHeader />` e `<ListingHeader />`):**
   - Títulos de página usam borda inferior limpa (`border-b border-border pb-4`), **nunca** dentro de um `<Card>` encaixotado no topo.
2. **Listagens e Tabelas Padronizadas (`<ListingFilters />` + `<DataTableCard />` + `<ColumnSelector />`):**
   - Toda grade de dados possui listras zebra sutis, destaque de linha no hover, cabeçalho de ações com ícone de raio (`<IconBolt />`), menu de ações Kebab `28x28` (`<ActionMenu />` com ícone + rótulo) e seletor de colunas visíveis `28x28` (`<ColumnSelector />`) persistido por usuário no banco de dados.
3. **Inputs Canônicos:**
   - `<ClearableInput />` (com botão `X` para limpeza rápida), `<MaskedInput />` (datas `DD/MM/AAAA`, CPF/CNPJ, telefone, CEP), `<SearchableSelect />` (combobox pesquisável) e `<Switch />` Radix.
4. **Proibição de Badges Decorativos em Menus, Cabeçalhos e Selects:**
   - É proibido poluir sidebars, títulos de páginas, abas ou selects com `<Badge>` decorativos. Badges são restritos exclusivamente a células de status dentro de tabelas/cards de dados.
5. **Ícones Oficiais (`@tabler/icons-react`) e Tipografia Semântica:**
   - Uso exclusivo de `@tabler/icons-react` e variáveis semânticas (`bg-background`, `bg-card`, `text-foreground`, `text-muted-foreground`, `border-border`, `text-primary`).

---

## 3. Auditoria Determinística em `< 5ms` (`sf audit-design`)

O binário Rust `./tools/sf-cli/target/release/sf audit-design` inspeciona toda a árvore `apps/web/src/features/` e `apps/api/src/slices/` em menos de 5 milissegundos (integrado como Passo 0 do `python3 tools/scripts/verify.py`), bloqueando automaticamente:
- Uso de cores hardcoded proibidas ou falta de suporte a tema;
- Presença de `<Badge>` em cabeçalhos, menus ou barras de filtro;
- Falta de testes ou violação da estrutura de fatias verticais.
