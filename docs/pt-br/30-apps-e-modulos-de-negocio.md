# 30. Apps & Módulos de Negócio (ERP, Suprimentos, Finanças, Chamados & Conversa)

> **Arquitetura Multi-App (`AppLauncher`):** O SoftForge organiza suas fatias em Aplicativos temáticos acessíveis pelo seletor de aplicativos no topo da barra lateral.

---

## 1. Visão Geral dos Aplicativos Nativos

Além do núcleo **`SoftForge`** (Dashboard, Projetos, Conhecimento, MCP, Aparência, Empresa, Auditoria, Design System), do App **`Agêntico`** (`/ia/*`) e do App **`Arquivos`** (`/arq/*`), a plataforma inclui 6 aplicativos de negócio completos:

| Aplicativo (`appId`) | Rota Base | Fatias de Backend (`apps/api/src/slices/`) | Finalidade Principal |
| :--- | :--- | :--- | :--- |
| **Pessoas** | `/pes/*` | `pessoas`, `workspaces` (`members`), `brasilapi` | Cadastro unificado de Clientes, Fornecedores, Colaboradores, **Contatos (`/pes/contatos`)**, **Usuários & RBAC (`/pes/usuarios/*`)** e Grupos com consulta de CNPJ/CEP |
| **Suprimentos** | `/sup/*` | `suprimentos` | Gestão de Materiais, Serviços, Depósitos em 3 níveis (`P1`/`P2`/`P3`), Movimentações, Saldos, Seriais, Inventários e Auditoria de RAM |
| **Finanças** | `/fin/*` | `financas` | Contas Bancárias/Caixas, Plano de Categorias, Centros de Custo, Contas a Pagar, Contas a Receber, Extrato e Fluxo de Caixa |
| **Atendimento & Chamados** | `/tkt/*` | `tickets` | Central de Chamados (Helpdesk), Tarefas de Atendimento, Acionamentos de Campo (RFO), Canais & SLA, Segmentos, Status e Templates |
| **Conversa CRM** | `/crm/*` | `conversa`, `whatsapp` | Caixa de Entrada Omnichannel (`/crm/inbox` com pré-visualização de anexos estilo WhatsApp Web e códigos `CNV-XXXX`), Página Isolada de Auditoria (`/crm/conversas/CNV-XXXX`), Funil CRM, Contatos (com vínculo opcional 1:1 a Pessoas), Grupos, Canais, Agendamentos, Social, Agente IA e Resultados |
| **Chat IA** | `/app/chat-ia/*` | `ai_chat` | Assistente conversacional multi-modelo integrado ao contexto e documentos do workspace |
| **Minha Conta** *(Sistema / Rodapé)* | `/conta/*` | `profile`, `auth`, `pessoas` (`me/address`), `billing` | Central pessoal acessada pelo rodapé da sidebar (`showInLauncher: false`, fora da grade 9-pontos e da Home, buscável via `Ctrl+K`): **Perfil** (`/conta/perfil` — cargo, departamento, bio, avatar e fonte individual), **Meu Feed** (`/conta/feed` — publicações no workspace + `AuditLog` e base `?user_id=` para futura Intranet), **Endereço** (`/conta/endereco`), **Segurança** (`/conta/seguranca`) e **Pagamentos** (`/conta/pagamentos`, exclusivo `owner`/`admin`) |

---

## 2. Regras de Domínio em Destaque: App `Suprimentos` (`P1` / `P2` / `P3`)

O módulo de **Suprimentos** modela a estrutura logística em uma árvore hierárquica de 3 níveis (`TreeGrid` interativo em `/app/suprimentos/depositos`):
- **Nível 1 (`P1 — Solicitante`) e Nível 2 (`P2 — Regional`):** Níveis puramente organizacionais/agrupadores (possuem apenas nome, **sem código**).
- **Nível 3 (`P3 — Depósito Físico`):** Único nível que armazena estoque físico real e possui código operacional.
  - **Operações Exclusivas em `P3`:** Abertura de **Inventários** (`+ Novo Inventário`), **Movimentações de Estoque**, **Estoque Serializado** e **Auditoria de RAM** operam exclusivamente sobre **Depósitos Físicos (`P3`)**.
  - **Consolidação Inteligente em `Saldos`:** A tela de **Saldos de Estoque** permite filtrar tanto por um Depósito Físico (`P3`) específico quanto consolidar automaticamente todos os estoques de uma Regional (`P2`) ou de um Solicitante (`P1`).
