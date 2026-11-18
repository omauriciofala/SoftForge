# 30. Business Apps & Modules (ERP, Supplies, Finance, Tickets & Conversa)

> **Multi-App Architecture (`AppLauncher`):** SoftForge groups vertical slices into dedicated thematic Applications accessible from the top-left App Launcher.

---

## 1. Native Business Applications

- **`Arquivos` (`/app/arquivos/*`):** FileBrowser Quantum + Obsidian-style file manager (`Início`, `Meus Arquivos`, `Compartilhados`, `Anexos de Módulos`, `Links Externos`, `Lixeira`) with short `ARQ-XXXX` codes for MCP agents.
- **`Pessoas` (`/pes/*`):** Unified Customers, Suppliers, Employees, Contacts (`/pes/contatos`), Users & RBAC (`/pes/usuarios/*`), and Groups directory with automatic CNPJ/CEP lookup via `brasilapi`.
- **`Suprimentos` (`/sup/*`):** Materials, Services, 3-tier Depot hierarchy (`P1 Requester` / `P2 Regional` without code, and `P3 Physical Depot` for Inventories, Stock Movements, Serialized Stock, and RAM Auditing), and consolidated Stock Balances.
- **`Finanças` (`/fin/*`):** Bank/Cash Accounts, Categories, Cost Centers, Accounts Payable/Receivable, Statements, and Cash Flow.
- **`Atendimento & Chamados` (`/tkt/*`):** Helpdesk Tickets, Tasks, Field Dispatch (RFO), SLA Channels, Segments, Statuses, and Templates.
- **`Conversa CRM` (`/crm/*`):** Omnichannel Inbox (`/crm/inbox` with WhatsApp Web-style attachment preview stage and `CNV-XXXX` reference codes), Isolated Audit Page (`/crm/conversas/CNV-XXXX`), CRM Pipeline, Contacts (with optional 1:1 Person link), Groups, Channels, Bookings, Social, AI Agent, and Analytics.
- **`Chat IA` (`/app/chat-ia/*`):** Multi-model conversational AI workspace assistant.
