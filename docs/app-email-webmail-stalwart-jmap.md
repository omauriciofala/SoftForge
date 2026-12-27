# App E-mail — Webmail Corporativo (Stalwart JMAP & SMTP Pessoal)

> Webmail V2 com Sidebar Principal única e dinâmica, repositório pessoal estritamente isolado por usuário, caixas compartilhadas da equipe (`/mail/compartilhado`), SMTP Pessoal global cifrado (`/mail/config/smtp`) gravando cópia em `Enviados`, JMAP direto contra Stalwart (incluindo `Email/import` para migração via **ToolBox**), vinculação com Pessoas e Hub Arquivos (`ARQ-XXXX`) + 6 tools MCP.

---

## Visão Geral e Arquitetura (`ADR-0011` / `ADR-0013`)

O **App `E-mail`** (`/mail/*`) integra **JMAP RFC 8620/8621**, **JMAP Sieve RFC 9661** (`urn:ietf:params:jmap:sieve`), **Management API** diretamente ao **Stalwart Mail Server v1.1.1** (`STALWART_BASE_URL`) e **SMTP Pessoal global por usuário** (`smtp_client.py`).

### Princípios Arquiteturais

1. **Sidebar Única Dinâmica (Zero Sub-Sidebar Redundante — `ADR-0007`):**
   - `WebmailView` exibe apenas 2 colunas funcionais (Lista de Conversas + Painel de Leitura), eliminando a sub-sidebar interna redundante de 240px.
   - A navegação estende dinamicamente a Sidebar Principal por meio de `apps/web/src/features/sidebar-registry.ts` (`import.meta.glob("./*/sidebar.{ts,tsx}")`) + `webmail/sidebar.tsx` sem criar acoplamento estático no `DashboardLayout.tsx` (preservando 100% o *Deletion Test* do `prune_slices.py`).
   - `Entrada` e `Compartilhado` oferecem submenus expansíveis por conta com contagem de não lidos e a seção `Pastas` suporta criação/renomeação/exclusão de pastas personalizadas diretamente na Sidebar Principal.
2. **Isolamento Estrito do Repositório Pessoal vs. `Compartilhado`:**
   - **Repositório Pessoal:** Cada usuário vê em `Entrada`, `Favoritos`, `Enviados`, `Rascunhos`, `Arquivo`, `Spam`, `Lixeira` e `Pastas` exclusivamente as contas `personal` de sua titularidade (`owner_user_id == user.id`). Mesmo usuários `Owner` do Workspace não veem caixas pessoais de colaboradores misturadas na Inbox (a governança permanece em `/mail/config/contas`).
   - **`Compartilhado` (`/mail/compartilhado`):** Exibe exclusivamente caixas `shared` em que o usuário consta em `webmail_account_members`, com abas rápidas de pasta (`Entrada`, `Enviados`, `Rascunhos`, `Arquivo`, `Lixeira`) no topo da lista.
3. **SMTP Pessoal Global + Regra de Remetente (`De:`):**
   - Persistido globalmente em `webmail_user_smtp_configs` (`UNIQUE(user_id)`) com senha cifrada (`SHA256-CTR + HMAC-SHA256` derivado de `SECRET_KEY`) e endereço `from_email` travado estritamente em `user.email` em `/mail/config/smtp`.
   - No fluxo pessoal o envio exige SMTP Pessoal ativo (`WEBMAIL_PERSONAL_SMTP_REQUIRED` quando ausente/desativado) e grava cópia na pasta `Enviados` (`Sent`) da caixa pessoal no Stalwart via JMAP.
   - Em `Compartilhado`, o operador alterna facilmente entre responder como **Caixa Compartilhada** (Stalwart JMAP) ou como **Meu Usuário** (SMTP Pessoal).
4. **Pega-Tudo (`catchAllAddress`) & Encaminhamento Automático Sieve (`redirect :copy`):**
   - Gerenciamento de `catchAllAddress` por domínio (`/mail/config/dominios`) e script `sf_auto_forward` via `SieveScript/set` (`/mail/config/contas`) mantendo cópia local e ignorando Spam.
5. **Integração com `Arquivos` (`ARQ-XXXX`), `Pessoas` (`/pes`) e Anti-XSS:**
   - Salvar/anexar arquivos do Hub `Arquivos`, autocomplete/vínculo no diretório de `Pessoas` e sanitização XSS estrita (`sanitize_email_html` + `<iframe>` sandbox).
6. **Importação JMAP (`Email/import`) e Integração com o App `ToolBox` (`/tools`):**
   - `StalwartClient.import_email` (`apps/api/src/slices/webmail/stalwart_client.py`) realiza upload de blobs **RFC 5322** e invoca o método JMAP `Email/import`, preservando `receivedAt`, flags/`keywords` (`$seen`, `$flagged`, `$draft`) e mapeamento de pastas (`mailboxIds`).
   - Esse contrato alimenta a fatia vertical **`toolbox`** (`/tools`) para migração e *Delta Sync* idempotente de caixas **Gmail / Google Workspace** (via Google OAuth 2.0 / Gmail API ou IMAP + Senha de App com extensão `X-GM-EXT-1`) e servidores **IMAP** externos diretamente para as caixas Stalwart do workspace.

## Modo Fórum / Tópico (`/mail/*` — `C84-BRW` / `EBK-XFB`)

- **Stream contínua estilo Flarum ocupando 100% na horizontal (`softforge_webmail_view_mode`):** ao abrir qualquer conversa no App `E-mail`, o painel de leitura (`WebmailReadingPane` + `WebmailTopicTimeline`) exibe por padrão uma stream flat (`divide-y divide-border`, `w-full max-w-none`, sem cartões encaixotados nem margem centralizada) com avatar circular lateral do autor, mantendo no cabeçalho o alternador discreto `Modo Tópico | Visão Clássica` persistido em `localStorage` (default `"forum"`).
- **Cabeçalho limpo, altura fluida e corte automático de citações (`···`):** remove prefixos repetidos (`Re:`, `RES:`, `Enc:`, `Fwd:`) apenas na exibição do título do tópico, lista participantes únicos, numera cada post (`#1`, `#2`, ...), abre todas as mensagens (`1..N`) com altura automática e sanitização defensiva no cliente (`emailForumParser.ts`, removendo `<style>`/`<script>`/`on*` e impondo `target="_blank" rel="noopener noreferrer"`), recolhendo automaticamente o histórico citado repetido atrás do botão `··· Mostrar trecho citado`.
- **Anexos diretos nos posts:** anexos não-inline aparecem como cartões compactos visíveis abaixo do texto do post correspondente com ações **Baixar** e **Guardar em Arquivos** (`ARQ-XXXX`), mantendo imagens inline ocultas dos cartões.
- **Ações e resposta inline no rodapé de cada mensagem (`.Post-footer`) + placeholder Flarum:** cada post traz no rodapé os controles **Estrela**, **Encaminhar**, **Citar** e **Responder**. Clicar em **Responder** ou **Citar** abre o compositor inline diretamente no rodapé daquela mensagem com **`Reply-All` inteligente** (excluindo os endereços do próprio remetente), chips editáveis, anexos locais ou do Hub **Arquivos**, respeito às regras `personal_smtp` / `shared_account` (`ADR-0013`) e botão **Expandir editor** para o `WebmailComposerDock`. Ao final da stream, um campo leve **Escreva uma resposta...** expande sob demanda sem roubar espaço vertical durante a leitura — operando 100% sobre JMAP/Stalwart, sem novas tabelas no PostgreSQL.

## Rotas Principais

- `/mail/inbox` e `/mail/inbox/<accountId>` — Repositório Pessoal (`Entrada`)
- `/mail/compartilhado` e `/mail/compartilhado/<accountId>` — Caixas Compartilhadas da Equipe
- `/mail/favoritos`, `/mail/enviados`, `/mail/rascunhos`, `/mail/arquivo`, `/mail/spam`, `/mail/lixeira`
- `/mail/spam` — ao abrir uma mensagem, exibe a barra **Não é spam** (padrão Gmail): move a mensagem para a Caixa de Entrada e registra o remetente na allowlist (`webmail_spam_allowlist` + script Sieve gerenciado `sf_auto_forward`)
- `/mail/pasta/<accountId>/<mailboxId>` — Pastas Personalizadas do repositório pessoal
- `/mail/config/smtp` — SMTP Pessoal global do usuário (`/mail/config/{contas,dominios,assinaturas,ferias}` para administração/preferências)

## Ferramentas MCP (`slices/webmail/mcp.py`)

- `list_email_accounts` (`read`)
- `list_email_mailboxes` (`read`)
- `search_emails` (`read`, com filtro `scope`: `personal | shared | all`)
- `get_email_thread` (`read`)
- `create_email_draft` (`write`)
- `send_email_message` (`write`, com `send_mode`: `personal_smtp | shared_account`)
