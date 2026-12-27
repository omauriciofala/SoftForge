# Apps & Módulos de Negócio (ERP, Suprimentos, Finanças, Chamados, Conversa & ToolBox)

> **Arquitetura Multi-App (`AppLauncher`):** O SoftForge organiza suas fatias em Aplicativos temáticos acessíveis pelo seletor de aplicativos no topo da barra lateral.

---

## 1. Visão Geral dos Aplicativos Nativos

Além do núcleo **`SoftForge`** (Dashboard, Projetos, Conhecimento, MCP, Aparência, Empresa, Auditoria, Design System), do App **`Agêntico`** (`/ia/*`) e do App **`Arquivos`** (`/arq/*`), a plataforma inclui 8 aplicativos de negócio, conteúdo e utilitários completos:

| Aplicativo (`appId`) | Rota Base | Fatias de Backend (`apps/api/src/slices/`) | Finalidade Principal |
| :--- | :--- | :--- | :--- |
| **Pessoas** | `/pes/*` | `pessoas`, `workspaces` (`members`), `brasilapi` | Cadastro unificado de Clientes, Fornecedores, Colaboradores, **Contatos (`/pes/contatos`)**, **Usuários & RBAC (`/pes/usuarios/*`)**, Grupos com consulta de CNPJ/CEP e **Operação de Campo** (**Equipes `/pes/equipes`**, **Técnicos `/pes/tecnicos`**, **Ponto `/pes/ponto`** e **Faturas `/pes/faturas`**) |
| **Suprimentos** | `/sup/*` | `suprimentos` | Gestão de Materiais, Serviços (**LPU `/sup/servicos`**), Depósitos em 3 níveis (`P1`/`P2`/`P3`), Movimentações, Saldos, Seriais, Inventários e Auditoria de RAM |
| **Finanças** | `/fin/*` | `financas` | Contas Bancárias/Caixas, Plano de Categorias, Centros de Custo, **Lançamentos (`/fin/lancamentos`, 5 abas + toggle `Detalhar`)**, Contas a Pagar, Contas a Receber, Extrato e Fluxo de Caixa |
| **Atendimento & Chamados** | `/tkt/*` | `tickets` | Central de Chamados (Helpdesk) com modal de abertura reestruturado (`Solicitante*` primeiro filtrado por `is_requester`, herança `P1 → P2 → P3` nos depósitos e busca rápida na tabela), Tarefas de Atendimento, Acionamentos de Campo (RFO), **POPs / Infraestrutura (`/tkt/pops`)**, Canais & SLA, Segmentos, **Categorias / Tipos de Rede (`/tkt/cat`)**, Status e Templates |
| **Conversa CRM** | `/crm/*` | `conversa`, `whatsapp` | Caixa de Entrada Omnichannel (`/crm/inbox`) e **Grupos (`/crm/grupos`)** com bloqueio de envio em grupos restritos (`is_announce` / `is_participant`), composer unificado (`[Emojis | Figurinhas]`, **Templates de Mensagens** unificados via botão e `/`, pacotes de figurinhas compartilhados, reações bidirecionais, pré-visualização de anexos estilo WhatsApp Web, PTT e códigos `CNV-XXXX`), **layout dedicado estilo WhatsApp Mobile (`< 768px`)**, atualização em tempo real via **SSE Redis Pub/Sub** (`GET /conversa/events`), Página Isolada de Auditoria (`/crm/conversas/CNV-XXXX`), Funil CRM, Contatos com destaque visual de vínculo a Pessoa/Organização, Auto-Cadastro curto `/c/<token>` com templates de mensagem, Pastas de Favoritos com adição múltipla sequencial, Canais, Agendamentos, Social, Agente IA, **Chamadas de Voz WhatsApp 1:1** (botão Ligar, pop-up/dock WebRTC global, SSE `call.snapshot` e confirmação em 2 passos no Agente IA) e Resultados |
| **Docs** | `/doc/*` & `docs.exemplo.com` | `docs`, `storage` | Base de conhecimento corporativa estilo BookStack (Estantes, Livros M:N, Capítulos opcionais, Páginas Markdown com editor Split-View e histórico/restauração de revisões), listagens Grade/Lista com drill-down de estantes (`/doc/estantes/<slug>`), portal público híbrido (`public` vs `internal`) com abertura contextual autenticada via SSO cross-subdomain e **Manual do Desenvolvedor** (`/developers`, Scalar, guia de agentes MCP e `/llms.txt`) |
| **Chat IA** | `/app/chat-ia/*` | `ai_chat` | Assistente conversacional multi-modelo integrado ao contexto e documentos do workspace |
| **ToolBox** | `/tools/*` | `toolbox`, `webmail`, `brasilapi` | Central de utilitários operacionais com o **Importador Web de E-mails** (Gmail/Workspace via OAuth 2.0 ou IMAP `X-GM-EXT-1` → Stalwart JMAP `Email/import`), conexões cifradas permanentes, *Delta Sync* idempotente e **Consultas BrasilAPI (`/tools/br/*`: CNPJ, CEP v2, DDD, Feriados/Dias Úteis, Bancos, Participantes PIX e Tabela FIPE 4 passos)** |
| **Minha Conta** *(Sistema / Rodapé)* | `/conta/*` | `profile`, `auth`, `pessoas` (`me/address`), `billing` | Central pessoal acessada pelo rodapé da sidebar (`showInLauncher: false`, fora da grade 9-pontos e da Home, buscável via `Ctrl+K`): **Perfil** (`/conta/perfil` — cargo, departamento, bio, avatar e fonte individual), **Meu Feed** (`/conta/feed` — publicações no workspace + `AuditLog` e base `?user_id=` para futura Intranet), **Endereço** (`/conta/endereco`), **Segurança** (`/conta/seguranca` com vínculo/desvínculo explícito de conta Google OAuth2) e **Pagamentos** (`/conta/pagamentos`, exclusivo `owner`/`admin`) |
| **Carroz** | `/carroz/*` | `carroz` | Gestão multi-tenant de revendas de veículos, consulta FIPE, estoque/galeria, leads/propostas, fechamento de vendas, Vitrines Externas (captação via Agêntico/MCP e backfill de fotos), hidratação cloud-tier de mídia pública, **Diff de Sincronizações (`/catalog/sync-diff` e submenu `Novos Carros`)**, atalho rápido para a vitrine pública, moderação global SaaS e API headless para o frontend independente 2ª Geração |

---

## 2. Regras de Domínio em Destaque: App `Suprimentos` (`P1` / `P2` / `P3`)

O módulo de **Suprimentos** modela a estrutura logística em uma árvore hierárquica de 3 níveis (`TreeGrid` interativo em `/app/suprimentos/depositos`):
- **Nível 1 (`P1 — Solicitante`) e Nível 2 (`P2 — Regional`):** Níveis puramente organizacionais/agrupadores (possuem apenas nome, **sem código**).
- **Nível 3 (`P3 — Depósito Físico`):** Único nível que armazena estoque físico real e possui código operacional.
  - **Operações Exclusivas em `P3`:** Abertura de **Inventários** (`+ Novo Inventário`), **Movimentações de Estoque**, **Estoque Serializado** e **Auditoria de RAM** operam exclusivamente sobre **Depósitos Físicos (`P3`)**.
  - **Consolidação Inteligente em `Saldos`:** A tela de **Saldos de Estoque** permite filtrar tanto por um Depósito Físico (`P3`) específico quanto consolidar automaticamente todos os estoques de uma Regional (`P2`) ou de um Solicitante (`P1`).

---

## 3. App `ToolBox` (`/tools` — Fatia `toolbox`)

Introduzido na release `v1.1.42` (`Alembic 0080_add_toolbox_mail_importer`), o **App `ToolBox`** concentra utilitários operacionais de migração e manutenção do workspace:

- **Importador Web de E-mails (`Gmail / Google Workspace / IMAP → Stalwart`):**
  - **Autenticação e Segurança:** Suporta conexões reutilizáveis com credenciais cifradas (Alembic `0080` + `toolbox/crypto.py`), operando em dois modos:
    - **IMAP + Senha de App:** Conector IMAP completo com suporte nativo às extensões do Gmail (`X-GM-EXT-1`, `X-GM-LABELS` e `X-GM-MSGID`) e servidores IMAP padrão.
    - **Google OAuth 2.0 (Gmail API):** Fluxo web completo com configuração de credenciais por workspace (`GET/PUT /api/v1/workspaces/{workspace_id}/toolbox/oauth/google/config` e `/oauth/google/authorize` + callback).
  - **Execução Assíncrona, Controle e Delta Sync (`/api/v1/workspaces/{workspace_id}/toolbox/*`):**
    - Jobs executados em lotes pelo worker **`Arq`** gravando mensagens no Stalwart via `StalwartClient.import_email` (JMAP `Email/import`), com registro de erros por item (`GET /jobs/{job_id}/errors`) e controle completo (**Pausar**, **Retomar** e **Cancelar**).
    - **Delta Sync Idempotente (`POST /jobs/{job_id}/delta`):** Sincroniza apenas mensagens novas desde a última execução sem duplicar e-mails já importados.
- **Consultas Públicas BrasilAPI (`/tools/br/*` — Fatia `brasilapi`, `v1.1.70`):**
  - **Tabela FIPE em 4 passos + Resiliência:** `GET /api/v1/brasilapi/fipe/marcas/{tipo}`, `veiculos/{tipo}/{marca}` (preservando `valor`), `anos/{tipo}/{marca}/{modelo}` e `detalhes/{tipo}/{marca}/{modelo}/{ano}` com `?tabela_referencia` opcional, fallback automático direto para `https://parallelum.com.br/fipe/api/v1`, cache **Redis-first** (com fallback transparente em memória) e índice local `fipe:code_index:<codigo>` auxiliando `GET /api/v1/brasilapi/fipe/preco/{codigo_fipe}` quando a fonte direta oscilar.
  - **Bancos, PIX & Dias Úteis:** `/brasilapi/banks` enriquecido com `logo_url` e `localizacao_sede`; novas rotas `GET /api/v1/brasilapi/pix/participantes` e `GET /api/v1/brasilapi/dias-uteis` (com calculadora em `/tools/br/feriados` usando `<MaskedInput mask="date" />`); mapeamento correto de erros upstream `429`/`502`/`503` sem mascarar como `400`.

---

## 4. Evoluções Operacionais de Campo (Onda 1 — `v1.1.54`) & Carroz

- **Núcleo Operacional de Campo (Migração `0100_add_wave1_pops_lpu_workers`):**
  - **Tickets (`tickets_pops`, `/tkt/pops`):** Cadastro hierárquico de POPs, Pontos de Presença, Tipos de Equipamento e Equipamentos (`/api/v1/workspaces/{workspace_id}/tickets/pops/*`, `/pop-points/*`, `/pop-equipment-types/*`, `/pop-equipments/*`).
  - **Suprimentos (`suprimentos_servicos`, `/sup/servicos`):** Evolução de catálogo e tabela de serviços LPU integrada aos módulos operacionais.
  - **Pessoas (`pessoas_equipes`, `pessoas_tecnicos`, `pessoas_ponto`, `pessoas_faturas`):** Endpoints `/pessoas/teams`, `/pessoas/workers`, `/pessoas/worker-attendances`, `/pessoas/worker-invoice-types` e `/pessoas/worker-invoices` (com fluxos de aprovação e pagamento).
- **Carroz — Vitrines Externas & Mídia Cloud-Tier (`v1.1.54`):**
  - Endpoint `POST /api/v1/workspaces/{workspace_id}/carroz/external-sources/{source_id}/backfill-photos`, botão dedicado em `ExternalSourcesPanel` e suporte no CLI (`tools/scripts/carroz_external_sync.py`) para reimportação de fotos faltantes de veículos captados.
  - Rotas públicas de mídia (`/api/v1/public/carroz/photos/{photo_id}` e logo da loja) integradas à hidratação on-demand via `ensure_file_local_hydrated` com `Cache-Control: public, max-age=604800`.
- **Carroz — Diff de Sincronizações & Atalho à Vitrine (`v1.1.67`):**
  - Tabela `carroz_external_sync_events` e colunas `previous_synced_at`/`last_sync_run_id` (`Alembic 0107_add_carroz_external_sync_events`) capturando entradas (`added`), alterações de preço (`price_changed`) e baixas (`removed_sold`) em todos os motores de sincronização.
  - Endpoint `GET /api/v1/workspaces/{workspace_id}/carroz/catalog/sync-diff` (janelas `last_sync`, `24h`, `7d`, `30d` e fallback Dia 1), submenu `Novos Carros` no satélite e atalho rápido para a vitrine pública no cabeçalho de `/carroz/painel` e no Drawer.
- **Carroz — Fluxo FIPE em 4 Passos (`v1.1.70` — `LWB-EHH`):**
  - Cascata `Tipo → Marca → Modelo → Ano → Detalhes` no `VehicleFormDrawer` interno e no `VehicleModal` do satélite, preenchendo automaticamente marca, modelo, ano, combustível, código FIPE, valor e mês de referência.
- **Conversa CRM — Chamadas de Voz WhatsApp 1:1 (`v1.1.67`):**
  - Chamadas de voz 1:1 entrantes e de saída reutilizando a instância `whatsmeow` existente (detalhes técnicos, endpoints `/conversa/calls/*` e configuração UDP WebRTC na página **Fatia WhatsApp (`whatsapp-whatsmeow`)**).
  - Overlay e dock flutuante global desacoplado via `import.meta.glob` em `DashboardLayout.tsx`, além de política de oferta de chamada em 2 passos no Agente IA (`/crm/agente`) com handoff assistido para operador humano. Na `v1.1.74` (`K75-237`), ganhou `<PreCallPopover />`, diagnóstico `GET /conversa/calls/diagnostics`, *ringback* outbound, medidores TX/RX, reconexão WebRTC automática via `/sdp`, botão **Ligar novamente** na timeline e persistência em disco no gateway Go.
- **App Finanças — Tela Operacional `Lançamentos` (`/fin/lancamentos`, `v1.1.71` — `EBJ-WRT`):**
  - Nova fatia `apps/web/src/features/financas_entries/` (seção `Caixa`) com cabeçalho operacional unificado (`+ Adicionar` + atalhos `Despesa`/`Receita`/`Transferência`, `Imprimir`, `Exportar CSV`, `Pesquisar`, `Filtros avançados`, `<ColumnSelector />`, `Conta ou Cartão`, `Situação`, navegador `< Mês de Ano >`, Switch `Detalhar` e 5 abas `Todos | Receitas | Despesas | Transferências | Recorrentes`), tabela compacta com 5 colunas extras sob demanda e modais inline canônicos (Novo/Editar, Baixa, Transferência e Anexos).
  - Backend `GET /financas/entries` estendido para aceitar `entry_type=all|receivable|payable|transfers|recurring`, consolidando transferências em 1 linha `Origem → Destino` com `counterpart_account_id`/`counterpart_account_name` em query batched sem N+1.
- **App ToolBox / Conta Azul — Transferências & Delta Sync (`v1.1.71` — `U3Y-CFS`):**
  - Importação idempotente de transferências (`/v1/financeiro/transferencias` → pares nativos `transfer_out`/`transfer_in` quitados + 2 `FinancasSettlement` vinculados por `recurrence_group_id`, reversíveis em `revert_conta_azul_job`) controlada pela flag `import_transfers`.
  - Otimização do Delta Sync em `create_only` consultando `ToolboxErpExternalLink` em lote para pular `GET /parcelas/{id}` em registros já vinculados, além de blindagem de `_reconcile_account_balances` para deduplicar contas externas apontando para o mesmo `FinancasAccount`.
- **App Pessoas — Sidebar Financeiro no Modal de Pessoa (`v1.1.72` — `U2G-WAU`):**
  - Aba `5. Financeiro` do modal universal de edição de Pessoa (`PersonFormModal`) organizada com sidebar lateral contendo **Extrato** (lançamentos ativos, KPIs por período, novo lançamento completo, baixa e anexos) e **Contas & PIX**.
- **App Carroz — Contato OLX e Fechamento Apenas Estoque Próprio (`v1.1.71` / `v1.1.73` — `5YR-GGZ`, `P87-SUH`):**
  - Migração `0112_add_carroz_vehicle_external_seller_contact` captura telefone/WhatsApp do anunciante OLX e exibe link 1-clique **`Abrir na OLX`** / **`Ver anúncio`** no painel interno (omitido da vitrine pública).
  - `POST /vehicles/{id}/sell` (`close_vehicle_sale`) valida `is_own_stock` e rejeita com HTTP `422` (`EXTERNAL_VEHICLE_SALE_NOT_ALLOWED`) qualquer fechamento de venda em veículos externos/OLX; o item **`Vender`** fica oculto na UI para esses veículos.
- **App Legendários — Multi-Tenant & Opt-In por Workspace (`v1.1.74` — `9JQ-HTE`):**
  - Opera de forma multi-tenant usando o `workspace_slug` do workspace ativo em `legendariosApi` e é registrado como fatia **opt-in** (`is_enabled=false` por padrão), oculta no Launcher/Startpage até ativação pelo Owner (com ETL `etl_migrate.py` resiliente a schemas legados do MariaDB).
