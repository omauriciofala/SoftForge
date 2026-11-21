# 31. App E-mail — Webmail Corporativo (Stalwart JMAP)

> Caixa de entrada unificada multi-conta, contas pessoais e compartilhadas de equipe, Pega-Tudo (Catch-All), encaminhamento Sieve, JMAP direto contra Stalwart, vinculação com Pessoas e Hub Arquivos (`ARQ-XXXX`) + 6 tools MCP.

---

## Visão Geral e Arquitetura (`ADR-0011`)

O **App `E-mail`** (`/mail/*`) é o cliente webmail corporativo nativo do SoftForge integrado via **JMAP RFC 8620/8621**, **JMAP Sieve RFC 9661** (`urn:ietf:params:jmap:sieve`) e **Management API** diretamente ao **Stalwart Mail Server v1.1.1** residente no host (`http://172.18.0.1:18080`).

### Princípios Arquiteturais

1. **Zero Espelhamento de Corpo em PostgreSQL:** Cabeçalhos leves, pastas customizadas e anexos são consultados sob demanda no Stalwart via JMAP. O PostgreSQL armazena exclusivamente o catálogo de governança multi-tenant (`webmail_domains`, `webmail_accounts`, `webmail_account_members`, `webmail_signatures`).
2. **Modelo Híbrido de Caixas (Pessoais + Equipe Compartilhada):**
   - **`personal` (1:1):** Caixa individual vinculada a um usuário titular do Workspace.
   - **`shared` (Equipe):** Caixa corporativa (ex.: `contato@uai21.com`) com permissões granulares por membro (`can_send`, `can_manage`) e alternância rápida na UI sem redigitar senha (autenticação *SASL Master Impersonation* no servidor).
3. **Pega-Tudo (`catchAllAddress`) & Encaminhamento Automático Sieve (`redirect :copy`):**
   - **Pega-Tudo por Domínio (`/mail/config/dominios`):** Define em `x:Domain.catchAllAddress` uma caixa ativa do domínio para receber mensagens enviadas a endereços ainda não criados (`PUT /admin/domains/{domain_id}/catch-all`).
   - **Encaminhamento Sieve por Caixa (`/mail/config/contas`):** Gerencia o script `sf_auto_forward` via `SieveScript/set` (`PUT /accounts/{account_id}/forwarding`), mantendo cópia local (`redirect :copy`), evitando auto-loop e ignorando mensagens marcadas como Spam (`X-Spam-Status: Yes` / `X-Spam-Flag: YES`).
4. **Visão Unificada + Filtro Rápido (`Todas as Caixas`):** Permite ler threads de todas as contas autorizadas ou filtrar uma caixa específica e gerenciar pastas personalizadas no Stalwart.
5. **Integração Sob Demanda com `Arquivos` (`ARQ-XXXX`) e `Pessoas` (`/pes`):**
   - **`Guardar em Arquivos`:** Salva qualquer anexo de e-mail recebendo código `ARQ-XXXX` sob `module_key="email"` e `context_group="email_threads"` com deduplicação `SHA-256`.
   - **`Anexar de Arquivos`:** Importa documentos do Hub `Arquivos` diretamente para blobs JMAP de saída no compositor.
   - **Autocomplete e Vínculo com `Pessoas`:** Autocomplete de `Para/Cc/Cco` em `/pes/todas` + criação/abertura de Pessoa a partir do remetente.
6. **Segurança Anti-XSS:** Todo corpo HTML é higienizado no servidor (`sanitize_email_html`) e renderizado em `<iframe sandbox="allow-popups allow-popups-to-escape-sandbox" />`.

## Rotas Principais

- `/mail/inbox` — Caixa de Entrada Unificada (`Entrada`)
- `/mail/favoritos`, `/mail/enviados`, `/mail/rascunhos`, `/mail/arquivo`, `/mail/spam`, `/mail/lixeira`
- `/mail/config/{contas,dominios,assinaturas,ferias}` — Contas, Equipe & Encaminhamento Sieve, Domínios, DKIM/DNS & Pega-Tudo (`Catch-All`), Assinaturas e Férias (`VacationResponse`)

## Ferramentas MCP (`slices/webmail/mcp.py`)

- `list_email_accounts` (`read`)
- `list_email_mailboxes` (`read`)
- `search_emails` (`read`)
- `get_email_thread` (`read`)
- `create_email_draft` (`write`)
- `send_email_message` (`write`)
