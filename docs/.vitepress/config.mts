import { defineConfig } from 'vitepress'

const sidebar = [
  {
    text: 'Primeiros Passos',
    items: [
      { text: 'Guia de Início Rápido (Quickstart)', link: '/inicio-rapido' },
      { text: 'Stack Tecnológica Oficial do SoftForge', link: '/stack-tecnologica' },
      { text: 'FAQ & Solução de Problemas (Troubleshooting)', link: '/faq-troubleshooting' },
    ],
  },
  {
    text: 'Arquitetura & Engenharia',
    items: [
      { text: 'Manual do Framework SoftForge', link: '/manual-do-framework' },
      { text: 'Contratos & OpenAPI 3.1', link: '/contratos-openapi' },
      { text: 'Design System Canônico (Padrão Tabler) & Auditoria Estática em Rust (sf audit-design)', link: '/design-system-tabler' },
      { text: 'Sistema de Temas & Multi-Frontends Agnósticos', link: '/sistema-de-temas' },
      { text: 'Interface Visual & Dashboard Unificado do Frontend', link: '/interface-dashboard' },
      { text: 'Política de Versionamento & Releases', link: '/versionamento-e-releases' },
      { text: 'Template Upstream & Repositório do Produto', link: '/template-upstream-e-produto' },
      { text: 'Deploy em Produção (VPS + Docker Compose + Caddy)', link: '/deploy-em-producao' },
    ],
  },
  {
    text: 'IA, MCP & Terminal PTY',
    items: [
      { text: 'Fluxo de Desenvolvimento com IA', link: '/desenvolvimento-com-ia' },
      { text: 'Fatia: Servidor MCP Nativo Auto-Descoberto (/mcp)', link: '/servidor-mcp-nativo' },
      { text: 'App Agêntico & Terminal Web PTY Persistente (/app/agentico/* — Tarefas, Hermes, Antigravity CLI, Claude Code, Codex & OpenCode)', link: '/terminal-pty-hermes-agy' },
      { text: 'Fatia: Gestor de Tarefas de Desenvolvimento & Servidor MCP para IA', link: '/dev-tasks-e-mcp' },
      { text: 'Fatia Vertical: Base de Conhecimento & pgvector (RAG)', link: '/knowledge-e-pgvector' },
      { text: 'Engenharia Reversa e Migração Segura de Legados', link: '/engenharia-reversa-e-migracao' },
      { text: 'Arquitetura de IA: Catálogo de Provedores, Centralização no Agêntico, Transcrição e Chat SSE', link: '/arquitetura-ia-provedores-agentico' },
    ],
  },
  {
    text: 'Fatias Core & Plataforma',
    items: [
      { text: 'Fatia: Storage & App Arquivos (FileBrowser Quantum + Código ARQ-XXXX)', link: '/storage-e-arquivos' },
      { text: 'Autenticação Social & OAuth2 (Google e GitHub)', link: '/autenticacao-oauth2' },
      { text: 'Fatia: Usuários no App Pessoas, Convites & RBAC (/pes/usuarios)', link: '/convites-e-membros-rbac' },
      { text: 'Fatia Vertical: Chaves de API & PAT (Machine-to-Machine)', link: '/api-keys-pat' },
      { text: 'Fatia Vertical: Auditoria & Compliance', link: '/auditoria-e-compliance' },
      { text: 'Fatia Vertical: Notificações In-App & WebSockets', link: '/notificacoes-websocket' },
      { text: 'Fatia Vertical: Webhooks Outbound', link: '/webhooks-outbound' },
      { text: 'Fatia Vertical: Billing & Assinaturas (Mercado Pago)', link: '/billing-mercado-pago' },
      { text: 'Fila Assíncrona & Background Workers (Arq + Redis)', link: '/background-workers-arq' },
      { text: 'Motor de Rate Limiting & Proteção Contra Abuso', link: '/rate-limiting' },
      { text: 'Fatia: Feature Flags & Toggles de Tenant', link: '/feature-flags' },
      { text: 'Internacionalização (i18n) & Localização Global', link: '/internacionalizacao-i18n' },
    ],
  },
  {
    text: 'Apps & Módulos de Negócio',
    items: [
      { text: 'Apps & Módulos de Negócio (ERP, Suprimentos, Finanças, Chamados, Conversa & ToolBox)', link: '/apps-e-modulos-de-negocio' },
      { text: 'Fatia Vertical: Motor OmniChannel WhatsApp & Repositório Único de Mídias (ADR-0009 / ADR-0010)', link: '/whatsapp-whatsmeow' },
      { text: 'App E-mail — Webmail Corporativo (Stalwart JMAP & SMTP Pessoal)', link: '/app-email-webmail-stalwart-jmap' },
    ],
  },
]

export default defineConfig({
  lang: 'pt-BR',
  title: 'SoftForge',
  description: 'Documentação para quem programa no SoftForge.',
  base: '/',
  cleanUrls: true,
  markdown: {
    config(md) {
      const fence = md.renderer.rules.fence!
      md.renderer.rules.fence = (tokens, idx, ...rest) =>
        tokens[idx].info.trim() === 'mermaid'
          ? `<MermaidDiagram code="${encodeURIComponent(tokens[idx].content)}" />`
          : fence(tokens, idx, ...rest)
    },
  },
  themeConfig: {
    sidebar,
    outline: { label: 'Nesta página', level: [2, 3] },
    docFooter: { prev: 'Anterior', next: 'Próxima' },
    darkModeSwitchLabel: 'Aparência',
    lightModeSwitchTitle: 'Usar tema claro',
    darkModeSwitchTitle: 'Usar tema escuro',
    sidebarMenuLabel: 'Menu',
    returnToTopLabel: 'Voltar ao topo',
    socialLinks: [{ icon: 'github', link: 'https://github.com/omauriciofala/SoftForge' }],
    editLink: {
      pattern: 'https://github.com/omauriciofala/SoftForge/edit/master/docs/:path',
      text: 'Sugerir mudança nesta página',
    },
    search: {
      provider: 'local',
      options: {
        translations: {
          button: { buttonText: 'Buscar', buttonAriaLabel: 'Buscar' },
          modal: {
            displayDetails: 'Mostrar detalhes',
            resetButtonTitle: 'Limpar busca',
            backButtonTitle: 'Fechar busca',
            noResultsText: 'Nenhum resultado para',
            footer: { selectText: 'abrir', navigateText: 'navegar', closeText: 'fechar' },
          },
        },
      },
    },
    notFound: {
      title: 'Página não encontrada',
      quote: 'Use o menu ou a busca para achar o que precisa.',
      linkText: 'Voltar ao início',
      linkLabel: 'Voltar ao início',
    },
  },
})
