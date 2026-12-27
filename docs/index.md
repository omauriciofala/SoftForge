# Documentação do SoftForge

Manual de quem programa no SoftForge. Mostra a versão que está em produção.

Para começar, siga o [Guia de Início Rápido](./inicio-rapido.md).

## Primeiros Passos

- [Guia de Início Rápido (Quickstart)](./inicio-rapido.md)
- [Stack Tecnológica Oficial do SoftForge](./stack-tecnologica.md)
- [FAQ & Solução de Problemas (Troubleshooting)](./faq-troubleshooting.md)

## Arquitetura & Engenharia

- [Manual do Framework SoftForge](./manual-do-framework.md)
- [Contratos & OpenAPI 3.1](./contratos-openapi.md)
- [Design System Canônico (Padrão Tabler) & Auditoria Estática em Rust (sf audit-design)](./design-system-tabler.md)
- [Sistema de Temas & Multi-Frontends Agnósticos](./sistema-de-temas.md)
- [Interface Visual & Dashboard Unificado do Frontend](./interface-dashboard.md)
- [Política de Versionamento & Releases](./versionamento-e-releases.md)
- [Template Upstream & Repositório do Produto](./template-upstream-e-produto.md)
- [Deploy em Produção (VPS + Docker Compose + Caddy)](./deploy-em-producao.md)

## IA, MCP & Terminal PTY

- [Fluxo de Desenvolvimento com IA](./desenvolvimento-com-ia.md)
- [Fatia: Servidor MCP Nativo Auto-Descoberto (/mcp)](./servidor-mcp-nativo.md)
- [App Agêntico & Terminal Web PTY Persistente (/app/agentico/* — Tarefas, Hermes, Antigravity CLI, Claude Code, Codex & OpenCode)](./terminal-pty-hermes-agy.md)
- [Fatia: Gestor de Tarefas de Desenvolvimento & Servidor MCP para IA](./dev-tasks-e-mcp.md)
- [Fatia Vertical: Base de Conhecimento & pgvector (RAG)](./knowledge-e-pgvector.md)
- [Engenharia Reversa e Migração Segura de Legados](./engenharia-reversa-e-migracao.md)
- [Arquitetura de IA: Catálogo de Provedores, Centralização no Agêntico, Transcrição e Chat SSE](./arquitetura-ia-provedores-agentico.md)

## Fatias Core & Plataforma

- [Fatia: Storage & App Arquivos (FileBrowser Quantum + Código ARQ-XXXX)](./storage-e-arquivos.md)
- [Autenticação Social & OAuth2 (Google e GitHub)](./autenticacao-oauth2.md)
- [Fatia: Usuários no App Pessoas, Convites & RBAC (/pes/usuarios)](./convites-e-membros-rbac.md)
- [Fatia Vertical: Chaves de API & PAT (Machine-to-Machine)](./api-keys-pat.md)
- [Fatia Vertical: Auditoria & Compliance](./auditoria-e-compliance.md)
- [Fatia Vertical: Notificações In-App & WebSockets](./notificacoes-websocket.md)
- [Fatia Vertical: Webhooks Outbound](./webhooks-outbound.md)
- [Fatia Vertical: Billing & Assinaturas (Mercado Pago)](./billing-mercado-pago.md)
- [Fila Assíncrona & Background Workers (Arq + Redis)](./background-workers-arq.md)
- [Motor de Rate Limiting & Proteção Contra Abuso](./rate-limiting.md)
- [Fatia: Feature Flags & Toggles de Tenant](./feature-flags.md)
- [Internacionalização (i18n) & Localização Global](./internacionalizacao-i18n.md)

## Apps & Módulos de Negócio

- [Apps & Módulos de Negócio (ERP, Suprimentos, Finanças, Chamados, Conversa & ToolBox)](./apps-e-modulos-de-negocio.md)
- [Fatia Vertical: Motor OmniChannel WhatsApp & Repositório Único de Mídias (ADR-0009 / ADR-0010)](./whatsapp-whatsmeow.md)
- [App E-mail — Webmail Corporativo (Stalwart JMAP & SMTP Pessoal)](./app-email-webmail-stalwart-jmap.md)
