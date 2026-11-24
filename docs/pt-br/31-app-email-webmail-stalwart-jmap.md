# 31. App E-mail — Webmail Corporativo (Stalwart JMAP & SMTP Pessoal)

> Webmail V2 com Sidebar Principal única e dinâmica, repositório pessoal estritamente isolado por usuário, caixas compartilhadas da equipe (`/mail/compartilhado`), SMTP Pessoal global cifrado (`/mail/config/smtp`) gravando cópia em `Enviados`, JMAP direto contra Stalwart, vinculação com Pessoas e Hub Arquivos (`ARQ-XXXX`) + 6 tools MCP.

---

## Visão Geral e Arquitetura (`ADR-0011` / `ADR-0013`)

O **App `E-mail`** (`/mail/*`) integra **JMAP RFC 8620/8621**, **JMAP Sieve RFC 9661** (`urn:ietf:params:jmap:sieve`), **Management API** diretamente ao **Stalwart Mail Server v1.1.1** (`http://172.18.0.1:18080`) e **SMTP Pessoal global por usuário** (`smtp_client.py`).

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
