# 30. Business Apps & Modules (ERP, Supplies, Finance, Tickets & Conversa)

> **Multi-App Architecture (`AppLauncher`):** SoftForge groups vertical slices into dedicated thematic Applications accessible from the top-left App Launcher.

---

## 1. Native Business Applications

- **`Arquivos` (`/app/arquivos/*`):** FileBrowser Quantum + Obsidian-style file manager (`Início`, `Meus Arquivos`, `Compartilhados`, `Anexos de Módulos`, `Links Externos`, `Lixeira`) with short `ARQ-XXXX` codes for MCP agents.
- **`Pessoas` (`/app/pessoas/*`):** Unified Customers, Suppliers, Employees, and Groups directory with automatic CNPJ/CEP lookup via `brasilapi`.
- **`Suprimentos` (`/app/suprimentos/*`):** Materials, Services, 3-tier Depot hierarchy (`P1 Requester` / `P2 Regional` without code, and `P3 Physical Depot` for Inventories, Stock Movements, Serialized Stock, and RAM Auditing), and consolidated Stock Balances.
- **`Finanças` (`/app/financas/*`):** Bank/Cash Accounts, Categories, Cost Centers, Accounts Payable/Receivable, Statements, and Cash Flow.
- **`Atendimento & Chamados` (`/app/tickets/*`):** Helpdesk Tickets, Tasks, Field Dispatch (RFO), SLA Channels, Segments, Statuses, and Templates.
- **`Conversa CRM` (`/app/conversa/*`):** Omnichannel Inbox, CRM Pipeline, Contacts, Groups, Bookings, Social, AI Agent, and Analytics.
- **`Chat IA` (`/app/chat-ia/*`):** Multi-model conversational AI workspace assistant.
