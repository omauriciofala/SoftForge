# Design System Canônico (Padrão Tabler) & Auditoria Estática em Rust (`sf audit-design`)

> **Fonte Única da Verdade Visual:** `DESIGN.md` + App `Design` em `/d/sf-design` (`DesignSystemView.tsx`)  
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
2. **Listagens, Alternância de Visão e Tabelas Padronizadas (`<ListingFilters />` + `<ViewModeToggle />` + `<DataTableCard />` + `<ColumnSelector />`):**
   - Toda grade de dados possui listras zebra sutis, destaque de linha no hover, cabeçalho de ações com ícone de raio (`<IconBolt />`), menu de ações Kebab `28x28` (`<ActionMenu />` com ícone + rótulo) e seletor de colunas visíveis `28x28` (`<ColumnSelector />`) persistido por usuário no banco de dados. Listagens que suportam visualização em cards e tabela adotam o alternador canônico `<ViewModeToggle />` integrado ao `<ListingFilters />` (ocultando automaticamente o `<ColumnSelector />` quando em modo Grade, padrão em `/arquivos`, `/doc/estantes` e `/doc/livros`).
3. **Inputs Canônicos:**
   - `<ClearableInput />` (com botão `X` para limpeza rápida), `<MaskedInput />` (datas `DD/MM/AAAA`, CPF/CNPJ, telefone, CEP), `<SearchableSelect />` (combobox pesquisável) e `<Switch />` Radix.
4. **Proibição de Badges Decorativos em Menus, Cabeçalhos e Selects:**
   - É proibido poluir sidebars, títulos de páginas, abas ou selects com `<Badge>` decorativos. Badges são restritos exclusivamente a células de status dentro de tabelas/cards de dados.
5. **Ícones Oficiais (`@tabler/icons-react`) e Tipografia Semântica:**
   - Uso exclusivo de `@tabler/icons-react` e variáveis semânticas (`bg-background`, `bg-card`, `text-foreground`, `text-muted-foreground`, `border-border`, `text-primary`).

---


6. **Barra de Abas (`ZONA 2.2`) e Botão Hambúrguer Canônico do Drawer (`v1.1.74` — `SG8-UL5`):**
   - A `ZONA 2.2` (`SessionAppTabBar`) permanece sempre visível (`38px`, `--sf-shell-top-offset: 86px`) exibindo o botão hambúrguer canônico (`IconMenu2`) fixo na extremidade direita fora do scroll horizontal (e à direita no header do `MobileShell`).
   - Substitui integralmente o antigo botão de engrenagem de drawer em `PageHeader`/`ListingHeader` e nas 6 views imersivas (`StartpageView`, `ConversaInboxView`, `ConversaGroupsView`, `AiChatView`, `WebmailView`, `TerminalView`), centralizando estado e abertura via `ShellDrawerProvider`/`ShellDrawerHost` no `DashboardLayout`. A regra é fiscalizada estaticamente por `sf audit-design`.

---

## 3. Auditoria Determinística em `< 5ms` (`sf audit-design`)

O binário Rust `./tools/sf-cli/target/release/sf audit-design` inspeciona toda a árvore `apps/web/src/features/` e `apps/api/src/slices/` em menos de 5 milissegundos (integrado como Passo 0 do `python3 tools/scripts/verify.py`), bloqueando automaticamente:
- Uso de cores hardcoded proibidas ou falta de suporte a tema;
- Presença de `<Badge>` em cabeçalhos, menus ou barras de filtro;
- Falta de testes ou violação da estrutura de fatias verticais.

---

## 4. Registro de Componentes e Raio-X AST (`ADR-0024`, `v2.0.12`)

O arquivo `apps/web/src/components/ui/registry.json` é o registro central dos componentes oficiais: versão, hash SHA-256, propriedades editáveis, presets e as tags HTML que cada um substitui.

- **Playground e Registro (`/d/sf-design/playground`):** catálogo com presets, blocos e edição ao vivo.
- **Raio-X e Padronização (`/d/sf-design/raio-x`):** mostra a adoção dos componentes oficiais, as tags HTML legadas (`<button>`, `<input>`, `<select>`, `<table>`) e os desvios de `DESIGN.md`. O leitor é `tools/scripts/design_xray_scanner.mjs`.
- **Substituição (`tools/scripts/design_codemod_swap.mjs`):** troca tags legadas por `Button`, `Input`, `ClearableInput` ou `SearchableSelect`, com simulação prévia (`dryRun`).
- **Trava no `verify.py`:** a verificação executa o leitor com `--check-registry` e reprova hash divergente ou aumento de tags legadas acima do teto registrado. Ao alterar um componente oficial, atualize também o registro.

---

## 5. Modo Design na Tela (somente `dev`)

Permite editar textos e propriedades diretamente na tela, com pré-visualização imediata. O lote salvo altera o código-fonte por AST e gera commit em `dev`: o Git continua sendo a única fonte da verdade. As rotas `/api/v1/design-mode/*` exigem administrador e respondem `404` em produção.

---

## 6. Palco Visual Grid 12 e Blueprints (`/d/sf-design/palco`)

O Palco monta telas com componentes reais em 12 colunas e gera código `.tsx` limpo, sem dependência de biblioteca de montagem. A composição é salva como **Blueprint** (`BP-XXXX`) e os conjuntos reutilizáveis como **Blocos**, ambos isolados por workspace na fatia `design_studio`.

Base: `/api/v1/workspaces/{workspace_id}/design-studio`.

| Método | Rota | Papel mínimo |
| :--- | :--- | :--- |
| `GET` | `/blueprints`, `/blueprints/{ref}`, `/blocks` | `viewer` |
| `POST` | `/blueprints`, `/blocks` | `member` |
| `PUT` | `/blueprints/{ref}` | `member` |
| `DELETE` | `/blueprints/{ref}`, `/blocks/{block_id}` | `admin` |

Agentes consultam o desenho pelas tools MCP de leitura `list_design_blueprints`, `get_design_blueprint` e `list_design_blocks`, e implementam a partir do código `BP-XXXX`.

---

## 7. Laboratório de Protótipos (`/d/prototipos`)

Reúne protótipos navegáveis com dados simulados, usados para validar uma tela antes da implementação. O primeiro é o de Solicitações.
