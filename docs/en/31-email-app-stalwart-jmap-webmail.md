# 31. Email App — Corporate Webmail (Stalwart JMAP)

> Unified multi-account inbox, personal and shared team mailboxes, domain catch-all, Sieve auto-forwarding, direct Stalwart JMAP integration, Pessoas & Arquivos (`ARQ-XXXX`) integration, and 6 native MCP tools.

---

## Architecture Overview (`ADR-0011`)

The **`E-mail` App** (`/mail/*`) is SoftForge's native corporate webmail client connected via **JMAP (RFC 8620/8621)**, **JMAP Sieve (RFC 9661)**, and **Management API** directly to the host **Stalwart Mail Server v1.1.1** (`http://172.18.0.1:18080`).

### Core Principles

1. **Zero Body Mirroring in PostgreSQL:** Message bodies and blobs remain in Stalwart RocksDB and are fetched on demand via JMAP. PostgreSQL stores multi-tenant governance records only (`webmail_domains`, `webmail_accounts`, `webmail_account_members`, `webmail_signatures`).
2. **Hybrid Mailbox Model (Personal + Shared Team):** Supports 1:1 personal mailboxes and shared team addresses with per-member `can_send` / `can_manage` permissions and instant account switching via server-side SASL master impersonation.
3. **Domain Catch-All (`catchAllAddress`) & Sieve Auto-Forwarding (`redirect :copy`):**
   - Routes unmapped recipients for a managed domain to a designated local mailbox via `x:Domain/set`.
   - Manages per-account `sf_auto_forward` Sieve scripts (`redirect :copy` with spam header filtering and loop prevention) directly on Stalwart.
4. **On-Demand `Arquivos` & `Pessoas` Integration:**
   - **Save to Storage (`ARQ-XXXX`):** Persists received email attachments under `module_key="email"` with `SHA-256` deduplication.
   - **Attach from Storage:** Streams workspace files into outbound JMAP blobs cleanly.
   - **Pessoas Sync:** Recipient autocomplete and one-click sender person lookup/creation.
5. **Defense-in-Depth HTML Sanitization:** Server-side HTML tag/attribute stripping combined with strict sandboxed `<iframe />` rendering.

## Primary Routes

- `/mail/inbox`, `/mail/favoritos`, `/mail/enviados`, `/mail/rascunhos`, `/mail/arquivo`, `/mail/spam`, `/mail/lixeira`
- `/mail/spam` — opening a message shows the **Não é spam** (Not spam) bar, Gmail-style: moves the message to the Inbox and records the sender in the allowlist (`webmail_spam_allowlist` + managed Sieve script `sf_auto_forward`)
- `/mail/config/{contas,dominios,assinaturas,ferias}` — Account/team management & Sieve forwarding, domains/DKIM/catch-all, signatures, and JMAP `VacationResponse`.

## Native MCP Tools (`slices/webmail/mcp.py`)

- `list_email_accounts`, `list_email_mailboxes`, `search_emails`, `get_email_thread`, `create_email_draft`, `send_email_message`.
